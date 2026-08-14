"""Maintainable prompt guidance derived from generation settings."""

from dataclasses import dataclass
from typing import Optional

from .card_templates import (
    default_template_for_mode,
    get_card_template,
    template_is_compatible_with_mode,
)
from .generation_settings import (
    GenerationSettings,
    card_limit_for_settings,
    coerce_generation_settings,
    get_card_mode_profile,
)
from ..intelligence.learning_intent import learning_intent_from_settings
from ..intelligence.intent_recommender import (
    answer_detail_for_intent, critic_expectations_for_intent,
)
from ..intelligence.deck_style import DeckStyleProfile


@dataclass(frozen=True, repr=False)
class PromptProfile:
    mode_id: str
    template_id: str
    card_limit: int
    guidance: str
    template_guidance: str
    answer_guidance: str
    language_guidance: str
    quality_rules: tuple[str, ...]
    learning_goal: str = "core_understanding"
    content_depth: str = "standard"
    answer_detail: str = "concise_core"
    critic_expectations: tuple[str, ...] = ()

    def __repr__(self) -> str:
        return (
            "PromptProfile("
            f"mode_id={self.mode_id!r}, template_id={self.template_id!r}, "
            f"card_limit={self.card_limit}, "
            f"quality_rule_count={len(self.quality_rules)})"
        )

    def as_prompt_text(self) -> str:
        rules = "\n".join(f"- {rule}" for rule in self.quality_rules)
        return (
            f"Card mode: {self.mode_id}\n"
            f"Card template: {self.template_id}\n"
            f"Mode guidance: {self.guidance}\n"
            f"Template guidance: {self.template_guidance}\n"
            f"Answer guidance: {self.answer_guidance}\n"
            f"Language guidance: {self.language_guidance}\n"
            f"Learning goal: {self.learning_goal}\n"
            f"Content depth: {self.content_depth}\n"
            f"Answer detail: {self.answer_detail}\n"
            f"Critic expectations: {', '.join(self.critic_expectations)}\n"
            f"Quality rules:\n{rules}"
        )


def build_prompt_profile(
    settings: Optional[GenerationSettings] = None,
    template_id: Optional[str] = None,
    deck_style_profile: DeckStyleProfile = DeckStyleProfile(),
) -> PromptProfile:
    if not isinstance(deck_style_profile, DeckStyleProfile):
        raise TypeError("deck_style_profile must be a DeckStyleProfile")
    resolved = coerce_generation_settings(settings)
    mode = get_card_mode_profile(resolved.card_mode)
    template = (
        default_template_for_mode(resolved.card_mode)
        if template_id is None
        else get_card_template(template_id)
    )
    if not template_is_compatible_with_mode(template, resolved.card_mode):
        raise ValueError(
            f"template {template.template_id!r} is not compatible with "
            f"card mode {resolved.card_mode!r}."
        )
    answer_guidance = (
        "Keep the answer short and direct, normally one or two sentences."
        if resolved.answer_length == "short"
        else "Keep the answer concise but allow a few short sentences or bullet points."
    )
    answer_guidance = _style_answer_guidance(
        answer_guidance,
        deck_style_profile,
    )
    language_guidance = {
        "auto": "Preserve the material's language unless a faithful answer requires otherwise.",
        "zh": "Write the cards in Simplified Chinese.",
        "en": "Write the cards in English.",
    }[resolved.language]
    intent = learning_intent_from_settings(resolved)
    return PromptProfile(
        mode_id=resolved.card_mode,
        template_id=template.template_id,
        card_limit=card_limit_for_settings(resolved),
        guidance=mode.prompt_guidance,
        template_guidance=(
            f"Front: {template.front_guidance} "
            f"Back: {template.back_guidance} "
            f"Ideal front shape: {template.ideal_front_shape}. "
            f"Ideal back shape: {template.ideal_back_shape}."
            + _style_template_guidance(deck_style_profile)
        ),
        answer_guidance=answer_guidance,
        language_guidance=language_guidance,
        quality_rules=(
            "Test exactly one knowledge point per card.",
            "Make the front specific and directly reviewable.",
            "Keep the back concise and answer the front directly.",
            "Do not combine multiple questions or knowledge points in one card.",
            "Do not use filler such as 'according to the material'.",
            "Do not invent facts beyond the supplied material.",
            "source_grounded: Treat supplied material as the only factual source.",
            "When uncertain, generate fewer and more conservative cards.",
            "Do not leave markdown table residue or formatting artifacts.",
            "Do not output prompt text, template instructions, or explanations.",
        ),
        learning_goal=intent.goal.value,
        content_depth=intent.depth.value,
        answer_detail=answer_detail_for_intent(intent),
        critic_expectations=critic_expectations_for_intent(intent),
    )


def _style_answer_guidance(base: str, profile: DeckStyleProfile) -> str:
    if not profile.enabled:
        return base
    if profile.answer_density_band == "concise":
        return base + " Deck style preference: favor a concise answer target."
    if profile.answer_density_band == "balanced":
        return base + " Deck style preference: allow balanced bounded detail."
    if profile.answer_density_band == "detailed":
        return base + " Deck style preference: allow richer bounded detail."
    return base


def _style_template_guidance(profile: DeckStyleProfile) -> str:
    if not profile.enabled:
        return ""
    preferences = []
    if "direct_question" in profile.question_style_patterns:
        preferences.append("prefer a direct-question front when compatible")
    elif "completion_prompt" in profile.question_style_patterns:
        preferences.append("prefer a completion-shaped front when compatible")
    elif "term_prompt" in profile.question_style_patterns:
        preferences.append("prefer a term-prompt front when compatible")
    if profile.bullet_ratio >= 0.5:
        preferences.append("prefer short bullets for multi-part answers")
    if not preferences:
        return ""
    return " Deck style preferences: " + "; ".join(preferences) + "."
