"""Check physical geometry of the pinned APKG chart. QtWebEngine is not iOS."""
import json


GEOMETRY = r"""(() => {
 const surface = document.querySelector('.af-window[open] .af-pane');
 if (!surface) return null;
 const [axis,body] = surface.querySelectorAll('img');
 const box = e => e.getBoundingClientRect();
 const map = (e, x, y) => [box(e).x + box(e).width * x / 2080,box(e).y + box(e).height * y / 1376];
 const i = [...document.querySelectorAll('.af-window')].findIndex(e=>e.open);
 // Bitmap centers used only for measuring which pixels are in the viewport.
 // Means, dispersions and time bases come from the separate author CSV.
 const [time, x, y1, y2] = [[0,544,776,644],[200,1080,380,644],[400,1616,908,512]][i];
 const points = [map(axis,124,230),map(axis,165,1057),map(body,x,y1),map(body,x,y2),map(body,x,1114)];
 function inside(p, el) {
    const r=box(el); return p[0]>=Math.max(0,r.left) && p[0]<=Math.min(innerWidth,r.right)
      && p[1]>=Math.max(0,r.top) && p[1]<=Math.min(innerHeight,r.bottom);
 }
 return JSON.stringify({time, scale:box(axis).width/2080, pane:[box(surface).x,box(surface).y,box(surface).width,box(surface).height],
  ink:30*box(axis).width/2080,
  sameScale:Math.abs(box(axis).width-box(body).width)<1.2 && Math.abs(box(axis).y-box(body).y)<1.2,
  visible:points.every((p,j)=>inside(p,(j<2?axis:body).parentElement)),points,
  caption:surface.parentElement.innerText, sameImage:axis.src===body.src && body.src===document.querySelector('img').src,
  filter:getComputedStyle(axis).filter, bw:getComputedStyle(surface).filter});
})()"""


def exercise(check, stable, js, web, shots, baseline, faces):
    from PyQt6.QtTest import QTest
    records = []
    direct = {}
    def capture(label):
        stable()
        QTest.qWait(90)
        assert web.grab().save(str(shots / (label + ".png")))
    for width,height in ((320,568),(375,667),(390,844),(430,932),(844,390)):
        for dark in (False,True):
            tone = "night" if dark else "day"
            if width in (320, 390) and 'class="af-reading"' in faces[4][0]:
                check(faces[4][0], "unassisted", width, dark, height=height)
                for index, stage in ((1, "open"), (2, "switch"), (2, "return")):
                    js(f"document.querySelectorAll('.af-window > summary')[{index}].click()")
                    state = stable()
                    key = f"direct-{width}-{tone}-{stage}"
                    capture(key)
                    if stage == "return":
                        assert state["imageWidth"] > 200 and not js("document.querySelectorAll('.af-window[open]').length")
                    else:
                        assert js("document.querySelectorAll('.af-window[open]').length") == 1
                        panel = json.loads(js(GEOMETRY))
                        panel["offset"] = js("window.scrollY")
                        panel["context_top"] = js("document.querySelector('.af-window[open] .af-reading').getBoundingClientRect().top")
                        assert "400 ms · A − B（μV）" in panel["caption"]
                        assert panel["sameScale"] and panel["sameImage"] and panel["filter"] == "none"
                        assert panel["visible"] and panel["context_top"] >= 0 and panel["offset"] == 0, panel
                        direct[key] = panel
            for n,idx in ((1,0),(1,1),(4,2)):
                key = f"panel-{width}-{tone}-{idx}"
                data = check(faces[n][0], key, width, dark, height=height)
                js(f"document.querySelectorAll('.af-window summary')[{idx}].click()")
                stable()
                js("document.querySelector('.af-window[open] .af-pane').scrollIntoView({block:'center'})")
                v = stable()
                values = json.loads(js(GEOMETRY))
                values.update(width=width, height=height, dark=dark, window=idx)
                records.append(values)
                if (width, dark, idx) in [(320, False, 1), (320,True,2), (390, False, 2),
                                          (430,True,1), (844,True,2), (375,False,0)]:
                    capture(key)
                assert v["overflow"] <= 1 and v["minControl"] >= 44, v
                assert all(x in values["caption"] for x in ("SD","μV","0 ms","● A","□ B"))
                assert values["sameScale"] and values["sameImage"] and values["filter"] == "none", values
                assert values["visible"] and values["ink"] >= 10, values
                js("document.querySelector('.af-window[open] summary').click()")
                assert stable()["imageWidth"] == data["imageWidth"]
            check(faces[4][0], "source-values", width, dark, height=height)
            js("document.querySelector('.af-data summary').click()")
            stable()
            js("document.querySelector('.af-grid').scrollIntoView({block:'center'})")
            table = js("""(() => {
              const t = document.querySelector('.af-grid');
              const rows = [...t.querySelectorAll('tbody tr')].map(r=>r.innerText);
              return [t.scrollWidth-t.clientWidth,rows.length,rows[5],t.querySelectorAll('th[scope]').length]
            })()""")
            assert table == [0, 7, "400\t−2\t1\t4\t0.7", 12], table
            if width in (320, 390) and dark:
                capture(f"values-{width}-{tone}")
    check(faces[4][0], "bw", 375, action=(
        "document.querySelector('.af-guide').style.filter='grayscale(1)';"
        "document.querySelectorAll('.af-window')[2].open=true;"))
    js("document.querySelector('.af-window[open] .af-pane').scrollIntoView({block:'center'})")
    capture("bw-375")
    for index in (2,5):
        check(faces[index][1], f"speech-{index}", 320, True, 125,
              'document.querySelector(".af-follow summary").click()', save=True)
    check(faces[1][0], "larger", 320, True, 150, 'document.querySelectorAll(".af-window")[1].open=true;')
    js("document.querySelector('.af-window[open] .af-pane').scrollIntoView({block:'center'})")
    capture("larger-320")
    assert json.loads(js(GEOMETRY))["visible"]
    check(baseline[4][0], "old", 390, height=844, action='document.querySelector(".afs-zoom").open=true;')
    js("document.querySelector('.afs-pan').scrollLeft=500")
    capture("old-390")
    (shots.parent / "panes.json").write_text(json.dumps(
        dict(engine="QtWebEngine", apple=False, method="pinned image coordinates inside the actual DOM clipping rectangles",
             direct=direct, equivalent_digit_height="30 source pixels scaled by measured image width", windows=records),
        indent=2, ensure_ascii=False), "utf8")
