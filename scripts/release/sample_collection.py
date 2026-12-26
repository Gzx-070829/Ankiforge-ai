"""Native, offline sample checks. Open only newly created collections."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def digest(data):
    return sha256(data).hexdigest()


@contextmanager
def isolated(parent):
    from anki.collection import Collection
    with TemporaryDirectory(dir=parent) as root:
        col = Collection(str(Path(root) / "collection.anki2"))
        try:
            assert col.db.scalar("select count(*) from notes") == 0
            yield col
        finally:
            col.close()


def load(col, path):
    from anki import import_export_pb2 as io
    log = col.import_anki_package(io.ImportAnkiPackageRequest(
        package_path=str(path), options=io.ImportAnkiPackageOptions(with_scheduling=True))).log
    assert len(log.new) == 6


def verify(col, rows, name, png, *, guides=False):
    from ankiforge_ai.agent.portable_fields import validate_fields
    db = col.db
    assert db.scalar("select count(*) from notes") == db.scalar("select count(*) from cards") == 6
    assert db.scalar("select count(*) from cards where type=0 and queue=0 and reps=0") == 6
    assert db.scalar("select count(distinct nid) from cards") == 6
    assert db.scalar("select count(distinct mid) from notes") == 1
    assert db.scalar("select count(distinct did) from cards") == 1
    media = Path(col.media.dir())
    assert [p.name for p in media.iterdir() if p.is_file()] == [name]
    assert (media / name).read_bytes() == png
    faces = {}
    for cid in db.list("select id from cards"):
        card = col.get_card(cid)
        fields = card.note().fields
        validate_fields(fields)
        n = rows.index(fields) + 1
        front, back = card.question(), card.answer()
        assert fields[0] in front and fields[1] in back
        if guides:
            assert len(fields) == 5 and (not fields[4] or fields[4] in front)
        assert all(not s or s not in front for s in (fields[1:4] if guides else fields[1:])) and "查看原页" not in front
        assert back.index(fields[1]) < back.index(fields[0])
        faces[n] = (front, back)
    assert len(faces) == 6 and db.scalar("select count(*) from revlog") == 0
    return faces


def export(col, out):
    from anki import import_export_pb2 as io
    assert not out.exists()
    count = col.export_anki_package(
        out_path=str(out), options=io.ExportAnkiPackageOptions(with_media=True, with_scheduling=False),
        limit=io.ExportLimit(deck_id=col.db.scalar("select did from cards")))
    assert count == 6
    with ZipFile(out) as z:
        assert not z.testzip()
    return digest(out.read_bytes())


def grade_once(col):
    from anki.scheduler_pb2 import CardAnswer
    col.decks.select(col.db.scalar("select did from cards"))
    queued = col.sched.get_queued_cards().cards[0]
    card = col.get_card(queued.card.id)
    card.start_timer()
    col.sched.answer_card(col.sched.build_answer(card=card, states=queued.states, rating=CardAnswer.GOOD))
    assert col.db.scalar("select count(*) from revlog") == 1


def snapshot(col):
    db = col.db
    return dict(notes=db.all("select id, guid, mid, flds, tags from notes order by id"),
                cards=db.all("select id, nid, did, ord, type, queue, due, reps, lapses from cards order by id"),
                history=db.scalar("select count(*) from revlog"))
