"""Round-trip the one card created in the live Windows workbench, outside the GUI."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def check(src):
    import anki.buildinfo as info
    from anki import import_export_pb2 as io
    from sample_collection import isolated
    record = json.loads((src/"report.json").read_text("utf8"))
    assert record["result"]=="closed" and record["saved"]["confirmed"]==1 and record["saved"]["records"]==[1,1,0]
    assert record["preconfirm"]["records"]==[0,0,0]
    evidence=record["approved_apkg"]
    origin=src/"confirmed.apkg"
    assert sha256(origin.read_bytes()).hexdigest()==evidence["file_sha256"]
    def load(collection,path):
        request=io.ImportAnkiPackageRequest(package_path=str(path),
                                           options=io.ImportAnkiPackageOptions(with_scheduling=False))
        return len(collection.import_anki_package(request).log.new)
    def snap(c):
        assert (c.note_count(),c.card_count(),c.db.scalar("select count(*) from revlog"))==(1,1,0)
        card=c.get_card(c.db.scalar("select id from cards"))
        note=c.get_note(card.nid)
        assert card.reps==0 and card.queue==0 and card.type==0
        assert "随身卡 8" in note.note_type()["name"]
        assert "5 ms" not in card.question() and "5 ms" in card.answer() and "200 Hz" in card.question()
        return list(note.fields),note.guid
    with TemporaryDirectory(prefix="forge-user-export-") as temp:
        clone=Path(temp)/"copy.apkg"
        with isolated(temp) as one:
            assert load(one,origin)==1
            baseline=snap(one)
            assert baseline[0]==evidence['fields']
            assert load(one,origin)==0 and snap(one)==baseline
            assert one.export_anki_package(out_path=str(clone),
                       options=io.ExportAnkiPackageOptions(with_scheduling=False, with_media=True),
                       limit=io.ExportLimit(deck_id=one.db.scalar("select did from cards")))==1
        with isolated(temp) as two:
            assert load(two,clone)==1 and snap(two)==baseline
            note=two.get_note(two.db.scalar("select id from notes"))
            note.fields[2]+=" · 验证手改保留"
            two.update_note(note)
            changed=snap(two)
            assert changed!=baseline and load(two,origin)==0 and snap(two)==changed
    return dict(anki=info.version, exported_sha256=evidence["file_sha256"], from_addon=record["package_sha256"],
                count=[1,1,0], question_hides_answer=True, repeat_unchanged=True,
                duplicate_preserved_edit=True, second_database_same_guid_fields=True,
                apple_device=False, actual_windows_workbench=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("src",type=Path)
    parser.add_argument("--packages",type=Path,required=True)
    args=parser.parse_args()
    assert __debug__
    sys.path[:0]=[str(args.packages.resolve(strict=True)),str(Path(__file__).resolve().parents[1] / "release")]
    result=check(args.src.resolve(strict=True))
    with (args.src/"roundtrip.json").open("x",encoding="utf8") as fp:
        json.dump(result,fp,indent=2)
    print(result)
