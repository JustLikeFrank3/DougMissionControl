"""Run the synthetic 46-minute synopsis through the real ledger and summary worker.

Default: deterministic extraction adapter with a reproduced oversized-chunk failure.
--live: use Douglas's configured local model on synthetic text in a disposable ledger.
--service-dir PATH selects an older checkout for before/after evaluation.
"""
import base64
import zlib
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import tempfile
import time

# Minute, category, verbatim evidence, distinguishing terms required in the note.
FINDINGS = [
    (1, "decision", "We decided to enable TLS for the Argon gateway.", "tls argon"),
    (3, "action", "Mira will publish the Argon runbook by Friday.", "mira argon runbook"),
    (6, "point", "The discussion focused on clock drift between Atlas nodes.", "clock drift atlas"),
    (9, "decision", "We decided to use the Quartz cache for the pilot.", "quartz cache pilot"),
    (12, "followup", "We could compare the Rhea encoder with the reference build.", "rhea encoder"),
    (15, "discovery", "The trace showed that HTTP retries doubled traffic on the Iris link.", "http retries iris"),
    (18, "action", "Omar will archive the Iris packet trace on Monday.", "omar iris trace"),
    (21, "hypothesis", "The untested hypothesis is that NTP jitter causes the Vela timeout.", "ntp jitter vela"),
    (23, "discovery", "The demonstration confirmed that Nova preserves MQTT ordering.", "nova mqtt ordering"),
    (25, "risk", "An expired Sable certificate blocks the rollout.", "sable certificate"),
    (28, "question", "Which process owns the Oriole queue after failover?", "oriole queue"),
    (31, "recommendation", "We recommend rate limiting the Finch endpoint before the pilot.", "rate limiting finch"),
    (35, "decision", "We reversed the Quartz cache decision and decided to use the Onyx cache for the pilot.", "reversed onyx cache"),
    (38, "implication", "The implication is that Atlas needs a larger replay buffer.", "atlas replay buffer"),
    (44, "action", "Lena will verify the Onyx rollback procedure by Tuesday.", "lena onyx rollback"),
]
REPEAT = 39 * 10
INVENTED = "Management approved a budget of 99000 dollars."


def transcript():
    setup = ["I am scrolling through the example on the shared screen.",
             "Give me a moment to find my place on this page.",
             "I can see the screen now and hear everyone clearly.",
             "Let me move the pointer so the diagram is visible.",
             "I will pause here while everyone catches up with the presentation.",
             "I am reading the same paragraph that is on the screen."]
    closes = ["Thank you for joining us today.", "Goodbye everyone.", "Have a good afternoon."]
    rows = [{"t0": i*6., "t1": i*6.+5.5, "speaker": "",
             "text": setup[i % len(setup)] + " Just another moment here." if i < 440 else closes[i % len(closes)]}
            for i in range(460)]
    for minute, _, sentence, _ in FINDINGS:
        rows[minute*10]["text"] = sentence
    rows[REPEAT]["text"] = FINDINGS[8][2]
    return rows


def pdf_contains(result, needle):
    data = base64.b64decode(result["pdf"])
    return any(needle in zlib.decompress(data[m.end():m.end()+int(m.group(1))])
               for m in re.finditer(rb"<< /Length (\d+) /Filter /FlateDecode >>\nstream\n", data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    rows = transcript()
    service = args.service_dir / "douglas-secretary.py"
    spec = importlib.util.spec_from_file_location("coverage_secretary", service)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory() as tmp:
        module.DIR = tmp
        module.AUDIO = os.path.join(tmp, "audio")
        ledger = module.Secretary()
        ident = "synthetic-coverage"
        sql = ledger.ledger
        sql.x("INSERT INTO sessions(id,scope,state,stage,consent,started,last,lines,audio_s) "
              "VALUES(?,'phone','stopped','ready','fixture',0,0,?,?)", ident,len(rows),len(rows)*6)
        for i, row in enumerate(rows):
            sql.x("INSERT INTO lines(session,span,i,t0,t1,text) VALUES(?,0,?,?,?,?)",
                  ident,i,row["t0"],row["t1"],row["text"])
        if not args.live:
            def scripted(messages):
                prompt = messages[-1]["content"]
                system = messages[0]["content"]
                if system != module.NOTES:
                    data = json.loads(prompt)
                    if system == module.R.MAP:
                        return json.dumps({"claims":[{"text":row[2],"lines":[row[0]]} for row in data]})
                    if system == module.R.AGENDA:
                        return json.dumps({"topics":[{"text":text,"lines":[n]} for n,text in data]})
                    if system == module.R.REDUCE_TOPICS:
                        return json.dumps({"topics":data[:7]})
                    if system == module.R.BRIEF:
                        return json.dumps({"brief":[{"section":"executive","text":text,"topics":[i]}
                                                    for i,text in data[:6]]})
                    if system == module.R.FOCUS:
                        return json.dumps({"claims":[]})
                    if system == module.R.SELECT:
                        return json.dumps({"selected":[]})
                    if system == module.R.COVER:
                        return json.dumps({"additional":[]})
                    if system == module.R.EDIT:
                        return json.dumps({"claims":[{"section":"executive" if "TLS" in text else "finding",
                                                      "text":text,"refs":[i]} for i,text in data]})
                    return json.dumps({"verdicts":[{"id":row["id"],"supported":True,
                                                    "lines":[s[0] for s in row["source"]]} for row in data]})
                visible = [int(n) for n in re.findall(r"^\[(\d+)\]",prompt,re.M)]
                if not visible:
                    return "The meeting covered the pilot."
                notes = []
                # Fault injection: an oversize call gives a valid but empty extraction.
                if len(visible) <= 50:
                    for minute,kind,sentence,_ in FINDINGS:
                        for i in ([minute*10,REPEAT] if minute==23 else [minute*10]):
                            if i in visible:
                                notes.append(dict(kind=kind,text=sentence,lines=[i]))
                    if 180 in visible:
                        notes.append(dict(kind="decision",text=INVENTED,lines=[180]))
                return json.dumps(dict(items=notes,memories=[],reminders=[],empty_reason="housekeeping" if not notes else ""))
            ledger.model = scripted
            ledger.room = lambda: 40000
        ledger.to_summarize(ledger.session(ident))
        start=time.monotonic()
        for _ in range(500):
            session=ledger.session(ident)
            if session["stage"]=="ready":
                break
            while args.live and ledger.talking():
                time.sleep(1)
            try:
                ledger.summarize(session)
            except module.Held:
                continue
        out=ledger.op_summary({"id":ident})
        sm,items=out["summary"],out["items"]
        if args.live and not args.baseline:
            print("Synthetic classifications:", [(it["lines"], it["kind"], it["owner"], it["due"]) for it in items])
        def matches(finding):
            minute,kind,_,anchors=finding
            return any(minute*10 in item["lines"] and all(w in item["text"].lower() for w in anchors.split())
                       for item in items)
        hits=[matches(f) for f in FINDINGS]
        critical=[i for i,f in enumerate(FINDINGS) if f[1] in ("decision","action")]
        result=dict(state=sm["state"], parts=sm["parts"], processed=sm["parts_done"], notes=len(items),
                    critical_hits=sum(hits[i] for i in critical), critical_total=len(critical),
                    other_hits=sum(hits[i] for i in range(len(hits)) if i not in critical), other_total=len(hits)-len(critical),
                    missing_minutes=[f[0] for ok,f in zip(hits,FINDINGS) if not ok],
                    elapsed_s=round(time.monotonic()-start,1))
        print(json.dumps(result),flush=True)
        if args.baseline:
            return
        assert sm["state"]=="done" and sm["parts"]==sm["parts_done"] and sm["parts"]>2
        assert result["critical_hits"]==len(critical) and result["other_hits"] >= .9*result["other_total"],result
        assert all(it["lines"] and it["times"]==[rows[i]["t0"] for i in it["lines"]] for it in items)
        assert not any("99000" in it["text"] for it in items)
        assert all(it["owner"] in ("","Mira","Omar","Lena") and it["due"] in ("","Friday","Monday","Tuesday") for it in items)
        assert sum("mqtt" in it["text"].lower() for it in items)==1
        assert not any(min(it["lines"])>440 for it in items)
        assert all(any(it["kind"]==kind and minute*10 in it["lines"] for it in items)
                   for minute,kind,_,_ in FINDINGS)
        assert all(it["text"] in " ".join(rows[i]["text"] for i in it["lines"]) for it in items)
        assert next(it for it in items if it["lines"][0]==90)["superseded_at"] == rows[350]["t0"]
        assert next(it for it in items if 230 in it["lines"])["lines"] == [230,REPEAT]
        assignments = {(it["owner"],it["due"]) for it in items if it["kind"]=="action"}
        assert assignments == {("Mira","Friday"),("Omar","Monday"),("Lena","Tuesday")}, assignments
        assert INVENTED not in sm["text"] and "[00:" not in sm["text"]  # minute zero contains only setup
        assert all(it["text"] != rows[90]["text"] or it["text"] not in sm["text"] for it in items)
        assert out["report"]["version"]==1
        assert all(c["text"] and c["lines"] and c["times"] for g in out["report"]["sections"] for c in g["claims"])
        counts=sm["counts"]
        spans=counts["chunks"]
        if args.live:
            print("Local usage:", json.dumps({"context":counts["context_window"],"duration":counts["duration_s"],
                  "transcript_tokens":counts["transcript_tokens"],"prompt_tokens":sum(m["input_tokens"] for m in spans),
                  "output_tokens":sum(m["output_tokens"] for m in spans),"sources":sorted({m["usage_source"] for m in spans}),
                  "inference_ms":sum(m["inference_ms"] for m in spans),"deduplicated":counts["duplicates"]}))
        assert [i for span in spans for i in range(span["first"],span["end"])]==list(range(len(rows)))
        assert counts["duplicates"] >= 1 and counts["transcript_tokens"]>0 and not counts["warnings"]
        assert all(m["input_tokens"]>0 and m["output_tokens"]>0 and m["inference_ms"]>=0 for m in spans)
        assert all(sentence not in json.dumps(counts) for _,_,sentence,_ in FINDINGS)
        sql.x("UPDATE sessions SET consent=? WHERE id=?", json.dumps({"confirmed":True}), ident)
        exported = ledger.op_export({"id":ident})
        assert pdf_contains(exported,b"Executive summary") and pdf_contains(exported,b"Full timestamped transcript")
        assert pdf_contains(exported,b"Goodbye everyone.")
        if not args.live:
            assert counts["dropped"]["is not in the lines it names"]==1
            # Rebuild just the brief from the unchanged extraction. Memory decisions and transcript survive.
            before = [dict(r) for r in sql.q("SELECT * FROM lines WHERE session=? ORDER BY span,i",ident)]
            sql.x("INSERT INTO candidates(session,n,kind,text,at,lines,state) VALUES(?,91,'memory','fixture',0,'[0]','dismissed')",ident)
            assert ledger.op_summarize({"id":ident,"report_only":True})["ok"]
            invoked = []
            def interrupted(messages):
                invoked.append(messages[0]["content"])
                if invoked[-1] == module.R.EDIT and invoked.count(module.R.EDIT)==1:
                    raise module.Held()
                return scripted(messages)
            ledger.model=interrupted
            ledger.summarize(ledger.session(ident))
            assert ledger.session(ident)["stage"]=="summarizing"
            digests = invoked.count(module.R.MAP)
            ledger=module.Secretary()
            ledger.model=interrupted
            ledger.summarize(ledger.session(ident))
            rerun=ledger.op_summary({"id":ident})
            assert invoked.count(module.R.MAP)==digests and module.NOTES not in invoked
            assert rerun["summary"]["state"]=="done" and rerun["report"]==out["report"]
            assert any(c["n"]==91 and c["state"]=="dismissed" for c in rerun["candidates"])
            assert before==sql.q("SELECT * FROM lines WHERE session=? ORDER BY span,i",ident)
            assert rerun["summary"]["counts"]["synthesis"]["inference_calls"]>0
            assert "calls" not in json.loads(sql.one("SELECT report FROM summaries WHERE session=?",ident)["report"])
            assert ledger.op_summarize({"id":ident,"report_only":True,"edit_verified":True})["ok"]
            calls_before=len(invoked)
            ledger.summarize(ledger.session(ident))
            edited=ledger.op_summary({"id":ident})
            assert edited["summary"]["state"]=="done" and module.NOTES not in invoked[calls_before:]
            assert module.R.MAP not in invoked[calls_before:]
            assert edited["candidates"]==rerun["candidates"]
            assert "inventory" not in edited["report"]
            assert json.loads(sql.one("SELECT report FROM summaries WHERE session=?",ident)["report"])["inventory"]
            assert ledger.op_summarize({"id":ident,"report_only":True,"edit_verified":True,"review_publication":True})["ok"]
            calls_before=len(invoked)
            ledger.summarize(ledger.session(ident))
            reviewed=ledger.op_summary({"id":ident})
            assert reviewed["report"]==edited["report"] and reviewed["candidates"]==edited["candidates"]
            assert module.NOTES not in invoked[calls_before:] and module.R.MAP not in invoked[calls_before:]
            # Restart on persisted part boundaries. Repeated summaries never borrow a previous generation's evidence.
            ledger.to_summarize(ledger.session(ident))
            ledger.summarize(ledger.session(ident))
            def damaged(messages):
                ledger.inference["warning"]="incomplete model output"
                return '{"items":[],"memories":[],"reminders":[],"empty_reason":"housekeeping"}'
            ledger.model=damaged
            ledger.summarize(ledger.session(ident))
            ledger=module.Secretary()
            def selectively_damaged(messages):
                if "[0]" in messages[-1]["content"]:
                    ledger.inference["warning"]="incomplete model output"
                return scripted(messages)
            ledger.model=selectively_damaged
            while ledger.session(ident)["stage"]=="summarizing":
                ledger.summarize(ledger.session(ident))
            partial=ledger.op_summary({"id":ident})["summary"]
            assert partial["state"]=="partial" and "incomplete model output" in partial["why"]
            assert partial["parts_done"]+1==partial["parts"] and partial["counts"]["retries"]
            assert pdf_contains(ledger.op_export({"id":ident}), b"Incomplete synopsis.")
            # Historical false-complete records are flagged on read, without rewriting the old report.
            sql.x("UPDATE summaries SET generation='',state='done' WHERE session=?",ident)
            assert ledger.op_summary({"id":ident})["summary"]["state"]=="partial"
            assert ledger.short(ledger.session(ident))["summary"]=="partial"
            assert sql.one("SELECT state FROM summaries WHERE session=?",ident)["state"]=="done"
            # Reporting clauses can vary while the underlying claim and word order stay intact.
            repeated=[dict(t0=0,text="The tests confirmed that Nova preserves MQTT ordering."),
                      dict(t0=15,text="Nova preserves MQTT ordering, as the tests confirmed.")]
            verified=module.P.checked({"items":[{"kind":"discovery","lines":[i]} for i in (0,1)]},
                                      repeated,0,2,extractive=True)
            assert module.P.merged([verified])["items"][0]["lines"]==[0,1]
            unrelated=[dict(t0=0,text="Mira will file the report about Friday with Omar.")]
            forged=module.P.checked({"items":[{"kind":"action","lines":[0],"owner":"Omar","due":"Friday"}]},
                                    unrelated,0,1,extractive=True)["items"][0]
            assert not forged["owner"] and not forged["due"]
        print("Synthetic coverage passed.")


if __name__ == "__main__":
    main()
