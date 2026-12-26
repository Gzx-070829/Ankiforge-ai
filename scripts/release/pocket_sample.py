"""Build and replay the RC1 synthetic APKG in fresh Anki core collections.

python -IB -X utf8 scripts/release/pocket_sample.py --packages PATH_TO_APP_PACKAGES --out NEW_DIR
Use --package PATH.ankiaddon to exercise the distributed runtime. Pass --sample
to verify the frozen APKG without rebuilding. --render --old PATH_TO_0254.apkg
also compares the chart with the pinned baseline in offscreen QtWebEngine.
Native exports include creation timestamps. Keep the first verified APKG bytes.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
import csv
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __package__:
    from .sample_collection import digest, export, grade_once, isolated, load, verify, snapshot
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from sample_collection import digest, export, grade_once, isolated, load, verify, snapshot

DECK = "AnkiForge · 随身复习 · 首次体验 RC1"
SAMPLE = "AnkiForge-Pocket-RC1.apkg"
FROZEN = "40342a8bb156e0b1f6e608a630bd7804bc97fd1f4b76800467221aaca20296e8"
LABELS = (("200 ms", "+4 μV"), ("0.52", "direct comparison"), ("是否独立", "1/9"),
          ("400 ms", "−6 μV"), ("0.29", "entirely above zero"), ("离散卷积", "y[2] = −3"))
PNG = "4b125f2bd85703e22bb4ea78a883bdc2f3e62f87dacab243b78aeabeac87bf12"
MEDIA = f"ankiforge-{PNG}.png"
CSV = "c4211e5081d81eccd70d447c8df19da6f5cef8a3eb8ac473777f4b0dd1e65314"


def source():
    """Retain every original pixel. Strip only the test PNG's density metadata."""
    from ankiforge_ai.agent import figure_windows, images
    base = ROOT / "examples/figures"
    raw = (base / "graph1.png").read_bytes()
    png = raw[:8] + b"".join(chunk for kind, chunk in images._chunks(raw) if kind != b"pHYs")
    assert digest(png) == PNG
    data = (base / "graph1.csv").read_bytes().replace(b"\r\n", b"\n")
    assert digest(data) == CSV
    rows = [tuple(map(float, row)) for row in list(csv.reader(data.decode("utf-8-sig").splitlines()))[1:]]
    plot = figure_windows._PLOTS[PNG]
    assert rows == [(plot.start + i * plot.step, *row) for i, row in enumerate(plot.rows)]
    return png


def examples(png):
    # This chart has an SD and 100 ms steps. Never borrow the 80 ms / SE
    # figure or values from the disposable desktop exercise.
    def chart(time, answer, extra):
        return dict(front=f"{time} ms 时 A、B 各是多少？\n求 A − B，写出算式与单位。",
                    back=answer, extra=extra, png=b64encode(png).decode(),
                    locator="合成事件电位图", quote="误差线表示均值上下各一个标准差。")

    yield chart(200, "A − B = 6 − 2 = +4 μV\nA 为 +6 μV，B 为 +2 μV。",
                "读实心圆和空心方块的中心。误差线的端点不代表均值。")
    question = "主持人问 “Is the slope higher in cohort A?” 请用一两句英语回应。\n\n"
    yield dict(front=question + "The estimated slopes on a common scale were 0.52 in cohort A (p=.03) "
               "and 0.46 in cohort B (p=.12).",
               back="The estimate is slightly higher in A. We’d need a direct comparison to say whether "
               "the slopes differ.\n自查　两组各自的 p 值不能回答组间差异。这里没有报告直接比较，也无法断定没做过。")
    yield dict(front="X 在 −1、0、1 上等可能取值。R 独立于 X，等可能取 +1 或 −1。\n令 Y = RX。\n\n"
               "X 和 Y 是否同分布、是否独立？比较联合概率和边缘概率的乘积。\n求协方差，再展开并计算 Var(2X − Y)。",
               back="同分布，不独立。\nP(X=0, Y=0) = 1/3，\nP(X=0) P(Y=0) = 1/9。\n"
               "Cov(X, Y) = 0\nVar(2X − Y) = 10/3",
               extra="X 为零时 Y 一定为零。随机变号保持对称分布，两者均值均为 0，方差均为 2/3。\n"
               "Cov(X, Y) = E[R] E[X²] = 0\nVar(2X − Y)\n= 4 Var(X) + Var(Y)\n− 4 Cov(X, Y)\n"
               "= (4 + 1) × 2/3 − 4 × 0\n= 10/3\n交叉项为零只用到了不相关。")
    yield chart(400, "A − B = (−2) − (+4) = −6 μV\nA 为 −2 μV，B 为 +4 μV。",
                "若得到 +6 μV，先核对相减顺序，再看是否误取了差的绝对值。")
    yield dict(front=question + "The difference in slopes (A minus B, on the same scale) was 0.29 "
               "with a 95% CI of 0.10 to 0.48.",
               back="Yes. A’s estimated slope is 0.29 higher, and the 95% interval for the difference "
               "is entirely above zero.\n自查　这次直接比较了斜率。区间支持 A 更高，未必支持 A 的绝对值更大。")
    yield dict(front="离散卷积 y = x ∗ h，求 y[2]。"
               "\n" r"\(x[-1]=3\)，\(x[0]=-1\)，\(x[2]=2\)"
               "\n" r"\(h[0]=4\)，\(h[2]=5\)，\(h[3]=-2\)"
               "\n其余样本均为零。\n列出乘积不为零的下标对（x 在前），写出各项乘积和总和。",
               back="y[2] = −3\n" r"\((-1, 3)→ -6\) \((0, 2)→ -5\) \((2, 0)→ 8\)\[-6-5+8=-3\]"
               "\n下标之和必须是 2。下标可以是 0。\n3 × (−2) = −6\n(−1) × 5 = −5\n2 × 4 = 8",
               extra="只把非零样本倒序排列，不能保证两个下标之和为 2。")


def rows_for(model, png):
    from ankiforge_ai.agent import collection, templates
    plan = templates.analyze(model)
    assert plan.pocket8
    return [list(collection.fields(dict(item, schema=4), plan=plan)) for item in examples(png)]


def verify_rows(col, rows, png):
    from ankiforge_ai.agent import templates
    from ankiforge_ai.agent.card_faces import pocket_8 as pocket
    assert col.db.scalar("pragma integrity_check") == "ok"
    assert col.decks.name(col.db.scalar("select did from cards")) == DECK
    model = col.models.get(col.db.scalar("select mid from notes"))
    assert model["name"] == pocket.NAME + " · 首次体验 RC1"
    assert rows == rows_for(model, png)
    assert [col.get_card(cid).note().fields for cid in col.db.list("select id from cards order by due")] == rows
    faces = verify(col, rows, MEDIA, png, guides=True)
    for n, (q, a) in faces.items():
        prompt, answer = LABELS[n-1]
        assert prompt in rows[n-1][0] and answer in rows[n-1][1] and answer not in q
        guide = rows[n-1][-1]
        assert bool(guide) == (n in (1, 4))
        for face in (q, a):
            assert face.count(pocket.SCRIPT) == int(bool(guide))
            assert not any(token in face.removesuffix(pocket.SCRIPT).lower() for token in
                           ("<script", "javascript:", "file://", "https://", "http://", "pycmd", "data:image"))
        if guide:
            assert guide in a and guide.count(MEDIA) == 6 and "● A 实线　□ B 虚线" in guide
            assert "均值 ± 1 SD" in guide and "320 ms" not in q and " = " not in q.removesuffix(pocket.SCRIPT)
            note = col.get_note(col.db.list("select nid from cards order by due")[n-1])
            preview, = templates.render(templates.analyze(model), note)
            assert "<script" not in preview["question"] + preview["answer"]
    assert "A 为 −2 μV，B 为 +4 μV" in rows[3][1] and "A − B = (−2) − (+4) = −6 μV" in rows[3][1]
    assert "1/3" in rows[2][1].split("<details")[0] and "1/9" in rows[2][1].split("<details")[0]
    assert "10/3" in rows[2][2] and all("afs-letter" in rows[i][1] for i in (1, 4))
    assert rows[5][1].split("<details")[0].count('class="af-pair"') == 3
    return faces


def run(a, temp):
    from anki import buildinfo, import_export_pb2 as io
    from ankiforge_ai.agent import templates
    a.out.mkdir(parents=True, exist_ok=False)
    png = source()
    sample = a.sample or a.out / SAMPLE
    with isolated(temp) as col:
        did = col.decks.id(DECK)
        model = templates.create_basic(col, study=True, study_version=8)
        model["name"] += " · 首次体验 RC1"
        col.models.update_dict(model)
        rows = rows_for(model, png)
        assert col.media.write_data(MEDIA, png) == MEDIA
        for i, fields in enumerate(rows):
            note = col.new_note(model)
            note.guid = f"afRC1pkt0{i}"
            note.fields[:] = fields
            col.add_note(note, did)
        expected = verify_rows(col, rows, png)
        if not a.sample:
            export(col, sample)
    req = io.ImportAnkiPackageRequest(package_path=str(sample),
                                     options=io.ImportAnkiPackageOptions(with_scheduling=False))
    # Recover an independent copy from the actual exported deck. Re-importing
    # unchanged notes can skip all their media, even after a missing-file check.
    with isolated(temp) as rescue:
        load(rescue, sample)
        backup = (Path(rescue.media.dir()) / MEDIA).read_bytes()
        assert backup == png
    if a.sample:
        assert (sample.parent / "补图" / MEDIA).read_bytes() == backup
    else:
        (a.out / "补图").mkdir()
        (a.out / "补图" / MEDIA).write_bytes(backup)
    with isolated(temp) as col:
        load(col, sample)
        faces = verify_rows(col, rows, png)
        assert faces == expected
        before = snapshot(col)
        assert not col.import_anki_package(req).log.new and snapshot(col) == before
        media = (Path(col.media.dir()) / MEDIA).resolve()
        assert media.is_relative_to(Path(temp)) and media.read_bytes() == png
        media.rename(Path(temp) / "held.png")
        assert MEDIA in col.media.check().missing and not media.exists()
        assert not col.import_anki_package(req).log.new and snapshot(col) == before
        recovered_by_reimport = media.exists()
        if not recovered_by_reimport:
            # Rehearse the documented desktop recovery with the collection
            # closed. Exclusive creation forbids overwriting even a racing file.
            col.close()
            try:
                with media.open("xb") as stream:
                    stream.write(backup)
            finally:
                col.reopen()
        assert media.read_bytes() == png and not col.media.check().missing
        assert snapshot(col) == before
        clone = a.out / "native-roundtrip.apkg"
        clone_sha = export(col, clone)
        grade_once(col)
        col.undo()
        assert snapshot(col) == before
    with isolated(temp) as col:
        load(col, clone)
        assert verify_rows(col, rows, png) == faces
        original = snapshot(col)
        note = col.get_note(col.db.scalar("select nid from cards order by due limit 1"))
        note.fields[2] += " · 我的手改"
        col.update_note(note)
        assert snapshot(col)["cards"] == original["cards"]
        col.undo()
        assert snapshot(col) == original
        col.update_note(note)
        edited = snapshot(col)
        assert "我的手改" in col.get_note(note.id).fields[2]
        assert not col.import_anki_package(req).log.new and snapshot(col) == edited
    report = dict(anki=buildinfo.version, sample=digest(sample.read_bytes()), png_sha256=PNG, csv_sha256=CSV,
                  frozen=digest(sample.read_bytes()) == FROZEN,
                  addon=digest(a.package.read_bytes()) if a.package else "source",
                  fields_sha256=digest(json.dumps(rows).encode()), native_reexport_sha256=clone_sha,
                  notes=6, cards=6, sides=12, media_files=1, revlog=0, same_on_reimport=True,
                  manual_edit_preserved=True, duplicate_import_recovered_media=recovered_by_reimport,
                  restored_media_sha256=digest(backup), native_rating_undo=True,
                  native_edit_undo=True, apple="not run")
    (a.out / "roundtrip.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report), flush=True)
    if a.render:
        sys.path.insert(0, str(ROOT / "scripts" / "checks"))
        from pocket_widths import inspect_widths
        from pocket_interaction import exercise
        # Only the original synthetic 0.25.4 comparison is permitted here.
        assert digest(a.old.read_bytes()) == "5fb9725a2d69d63155bd45c695ee0e74cd3964e2db3942b774b1e0a79571a5ca"
        with isolated(temp) as col:
            load(col, a.old)
            model = col.models.get(col.db.scalar("select mid from notes"))
            assert templates.card_faces.for_model(model) is templates.card_faces.LAYOUTS[7]
            previous = [col.get_card(cid).note().fields for cid in col.db.list("select id from cards order by due")]
            baseline = verify(col, previous, MEDIA, png, guides=True)
        inspect_widths(baseline, faces, MEDIA, png, a.out, a.packages, extension=exercise)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("packages", "out", "package", "sample", "old"):
        parser.add_argument("--" + name, type=lambda p: Path(p).resolve(), required=name in ("packages", "out"))
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.render and not args.old:
        parser.error("Use assertions. --render also requires --old.")
    with TemporaryDirectory(prefix="forge-pocket-") as folder:
        os.environ.update({k: folder for k in ("APPDATA", "LOCALAPPDATA", "HOME", "USERPROFILE")})
        sys.path.insert(0, str(ROOT / "scripts" / "trial"))
        from open_sample_lesson import local_only
        sys.addaudithook(local_only)
        sys.modules["aqt"] = None
        if args.package:
            with ZipFile(args.package) as package:
                assert not package.testzip()
                package.extractall(Path(folder) / "ankiforge_ai")
        sys.path[:0] = [folder if args.package else str(ROOT), str(args.packages)]
        import ankiforge_ai
        assert Path(ankiforge_ai.__file__).is_relative_to(Path(sys.path[0]) / "ankiforge_ai")
        run(args, folder)
