"""Run offline report-contract regressions with invented meetings and adversarial writer output."""
import copy
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("report", Path(__file__).with_name("douglas_report.py"))
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

def fixture(sentences, kinds):
    lines = [dict(t0=i*70.,t1=i*70.+4,text=s,speaker="") for i,s in enumerate(sentences)]
    items = [dict(lines=[i],kind=k,owner="",due="") for i,k in enumerate(kinds)]
    return lines, items

def render(lines, items, claims, rejected=()):
    before = copy.deepcopy(lines)
    stages = []
    def model(stage,instruction,data):
        stages.append(stage)
        if stage == "digest":
            return {"claims":[dict(text=row[2],lines=[row[0]]) for row in data]}
        if stage == "edit":
            return {"claims":claims}
        if stage == "coverage":
            return {"additional":[]}
        assert stage == "verify"
        # Judge sees original source with speaker and ID, never a writer's justification.
        for entry in data:
            assert all(t==lines[n]["text"] and who==lines[n]["speaker"] for n,who,t in entry["source"])
        return {"verdicts":[dict(id=e["id"],supported=e["claim"] not in [claims[i]["text"] for i in rejected],lines=[r[0] for r in e["source"]])
                            for e in data]}
    report = R.build(items,lines,model)
    assert lines==before and stages[0]=="digest" and stages[-1]=="verify"
    assert all(c["times"] == [lines[n]["t0"] for n in c["lines"]] for c in report["claims"])
    return report

def proposal(section,text,*refs):
    return dict(section=section,text=text,refs=list(refs))

def main():
    lines,items=fixture(["Um, we, we agreed to extend the gallery opening.",
                         "The infrared trial may reduce glare; this has not been established.",
                         "Priya will contact the lender by Thursday.",
                         "Application record Lender-742.", "Which frames can travel safely?","The gallery is closed on Sundays."],
                        ["decision","hypothesis","action","question","question","point"])
    items[2].update(owner="Priya",due="Thursday")
    draft=[proposal("executive","The gallery agreed to a longer opening.",0),
           proposal("finding","The lighting trial could help with glare, but its effect remains unconfirmed.",1),
           proposal("action","Priya will contact the lender.",2),
           proposal("question","Which frames are safe to transport?",4),
           proposal("question","Application Lender-742.",3),
           proposal("decision","The trial eliminated glare.",1),
           proposal("action","Marta will contact the lender.",2),
           proposal("decision","The gallery will stay open for 90 days.",0),
           proposal("finding","Sunday openings are available.",5),
           proposal("finding","The lighting trial could help with glare, but its effect remains unconfirmed.",1),
           proposal("executive","An unseen source supports this.",100)]
    report=render(lines,items,draft,{8})
    assert [c["text"] for c in report["claims"]]==[c["text"] for c in draft[:4]]
    assert (report["claims"][2]["owner"],report["claims"][2]["due"])==("Priya","Thursday")
    assert not report["warnings"] and "decision" not in [key for key,_,_ in R.grouped(report)]
    # A separate meeting: supplier changes depend on funding, and the pool's pump test failed.
    water,maintenance=fixture(["No pump passed the pressure test.","Funding for a replacement is unconfirmed.",
                               "We agreed to inspect the seals before buying a pump."],["discovery","risk","decision"])
    claims=[proposal("executive","A failed pressure test prompted a seal inspection.",0,2),
            proposal("finding","Replacement funding remains uncertain.",1),
            proposal("decision","The group agreed to inspect the seals before purchasing equipment.",2),
            proposal("action","The council approved replacement funding.",1),
            proposal("finding","All pumps passed the pressure test.",0)]
    out=render(water,maintenance,claims,{3,4})
    assert [c["text"] for c in out["claims"]]==[c["text"] for c in claims[:3]]
    assert R.normalize("um, open rewrite recipes update package versions.")=="OpenRewrite recipes update package versions."
    assert R.normalize("harness the wind and renovate the gallery.")=="harness the wind and renovate the gallery."
    assert R.normalize("ID-A7b runs 3.1.4, perhaps.")=="ID-A7b runs 3.1.4, perhaps."
    assert R.normalize("S A R I F scan with S B O M software; M C P server.")=="SARIF scan with SBOM software; MCP server."
    assert R.normalize("harness pipeline uses light speed and release on demand.")=="Harness pipeline uses LightSpeed and Release on Demand."
    assert R.normalize("renovate dependency versions.")=="Renovate dependency versions."
    mismatched=[dict(text="The lender can collect the paintings."),dict(text="Runoff damaged the sculpture base.")]
    assert R.related_evidence("Runoff damage near the sculpture.",mismatched,[0])[0]==1
    # A writer can omit the only actionable theme; the coverage pass contributes it,
    # and the verifier must see the original commitment again.
    calls=[]
    def omission(stage, instruction, data):
        calls.append(stage)
        if stage=="digest":
            return {"claims":[{"text":row[2],"lines":[row[0]]} for row in data]}
        if stage=="edit":return {"claims":[proposal("executive","Replacement funding remains uncertain.",1)]}
        if stage=="coverage":return {"additional":[proposal("decision","The team agreed to inspect the seals.",2)]}
        return {"verdicts":[dict(id=e["id"],supported=True,lines=[r[0] for r in e["source"]]) for e in data]}
    recovered = R.build(maintenance,water,omission)
    assert calls==["digest","edit","coverage","verify"]
    assert [c["section"] for c in recovered["claims"]]==["executive","decision"]
    assert R.checked_claim({"section":"action","text":"Priya will contact the lender by Tuesday."},
                           [2],items,lines) is None
    assert R.checked_claim({"section":"executive","text":"Lender-764 has approval."},[3],items,lines) is None
    assert R.checked_claim({"section":"finding","text":"Alex reported pressure loss."},[0],maintenance,water) is None
    vocabulary={0:"Museum Loan Desk (MLD) manages outgoing frames.", 18:"The museum lender is waiting.",
                19:"Send the paperwork to mld today.", 36:"The mixed-case identifier mld appears here."}
    anchors=R.resolved_terms(vocabulary)
    assert vocabulary[19]=="Send the paperwork to Museum Loan Desk (MLD) today."
    assert anchors=={19:{0}} and vocabulary[36]=="The mixed-case identifier mld appears here."
    unknown={2:"Send it to mld for the museum."}
    assert not R.resolved_terms(unknown) and unknown[2]=="Send it to mld for the museum."
    conflict={0:"Museum Loan Desk (MLD)",1:"Market Lending Division (MLD)",2:"The museum referred it to mld."}
    assert not R.resolved_terms(conflict)
    # An editorial rewrite never turns a rejected multi-clause next step into an unrelated fact.
    facts, selected=fixture([f"Inspect exhibit {i} for water damage." for i in range(18)],["point"]*18)
    facts[17]["text"]="Investigate runoff around the sculpture."
    inventory=[dict(text=r["text"],section="finding" if i<17 else "recommendation",lines=[i],times=[r["t0"]])
               for i,r in enumerate(facts)]
    # The editor must recover material information from transcript evidence even
    # when none of the old report's conclusions mentioned it.
    facts[12]["text"] = "The water sensor failed the pressure test."
    inventory[12]["text"] = "The exhibits were discussed."
    for item, line in zip(selected, facts):
        item["text"] = line["text"]
    observed = []
    def editor(stage, instruction, data):
        observed.append(stage)
        if stage=="agenda":
            assert any(n==12 and "sensor" in text for n,text in data)
            return {"topics":[dict(text=facts[i]["text"],lines=[i]) for i in (12,17)]}
        if stage=="brief":
            return {"brief":[dict(section="executive", text=facts[12]["text"], topics=[0]),
                             dict(section="recommendation", text="Someone approved a million-dollar replacement.", topics=[1])]}
        if stage=="repair":
            return dict(text=facts[17]["text"], lines=[17])
        assert stage=="verify"
        row=data[0]
        assert all(t==facts[n]["text"] for n,_,t in row["source"])
        cited=[n for n,_,t in row["source"] if t==row["claim"]]
        return {"verdicts":[dict(id=row["id"],supported=bool(cited),lines=cited)]}
    tally=dict(proposed=0,rejected=0,duplicates=0)
    warnings=[]
    compact=R.publish(inventory,selected,facts,editor,6000,warnings,tally)
    assert [c["text"] for c in compact]==[facts[i]["text"] for i in (12,17)]
    assert not warnings and "repair" in observed and tally["rejected"]==1
    warnings=[]
    assert R.publish(inventory,selected,facts,lambda *args:{},6000,warnings,tally)==inventory
    assert warnings
    # A late question in a long meeting gets original evidence, including the
    # adjacent qualification. A theme query can nominate but never certify prose.
    panels, notes = fixture([f"The panel catalog includes painting {i}." for i in range(80)], ["point"]*80)
    panels[65]["text"]="Could a shade protect the mural?"
    panels[66]["text"]="No one has tried the shade on this wall."
    for row, line in zip(notes, panels):
        row["text"]=line["text"]
    witnessed=[]
    def focused(stage, instruction, data):
        if stage=="agenda":return {"topics":[dict(text="A shade could protect the mural.",lines=[65])]}
        if stage=="assign":return {"assignments":[dict(id=4,topics=[0],search=["shade","mural"])],"detail":[]}
        if stage=="answer":
            witnessed.extend(n for n,_ in data["source"])
            return dict(text="A shade was proposed for the mural and remains untested.",lines=[65,66])
        if stage=="verify":
            row=data[0]
            assert row["source"] and any(n==66 and "No one has tried" in raw for n,_,raw in row["source"])
            return {"verdicts":[dict(id=0,supported=True,lines=[65,66])]}
        raise AssertionError(stage)
    output=R.publish([], notes, panels, focused, 6300, [], dict(proposed=0,rejected=0,duplicates=0))
    assert 65 in witnessed and 66 in witnessed and output[0]["lines"]==[65,66]
    assert R.response_format("agenda")["json_schema"]["schema"]["properties"]["topics"]["maxItems"] < 12
    assert R.response_format("verify")=={"type":"json_object"}
    # A decoder character ceiling used to cut valid prose in the middle of a word.
    # Limit collection sizes without making a fluent, evidence-supported sentence invalid.
    assert "maxLength" not in R.response_format("answer")["json_schema"]["schema"]["properties"]["text"]
    panels[66]["text"]="The team tested shutters; they have not tried the new coating."
    notes[66]["text"]=panels[66]["text"]
    def compare_methods(stage, instruction, data):
        if stage=="agenda":return {"topics":[dict(text="The shutters were tested.",lines=[66])]}
        if stage=="assign":return {"assignments":[dict(id=3,topics=[0],search=["shutters","coating"])],"detail":[]}
        if stage=="witnesses":return {"passages":[dict(line=66,quote="tested shutters")]}
        if stage=="answer":return dict(text="The team tested shutters.",lines=[66])
        if stage=="supported_parts":
            assert data["covered"]==["The team tested shutters."]
            return {"parts":[dict(text="The new coating remains untested.",evidence=[dict(line=10,quote="have not tried the new coating")])]}
        if stage=="verify":
            assert any(n==66 for n,_,_ in data[0]["source"])
            return {"verdicts":[dict(id=0,supported=True,lines=[66])]}
        raise AssertionError(stage)
    output=R.publish([],notes,panels,compare_methods,6300,[],dict(proposed=0,rejected=0,duplicates=0))
    assert output[0]["text"]=="The team tested shutters. The new coating remains untested."
    assert output[0]["lines"]==[66]
    # ASR may omit the question mark even when the actual words express uncertainty.
    panels[70]["text"]="We don't know why the museum lenders aren't using the docket"
    assert R.checked_claim(dict(text="Why are the lenders not using the docket?",section="question"),
                           [70],notes,panels)

    # The forwardable edition preserves a separate verified operational mechanism,
    # and prints an actual unresolved question only after checking its original speech.
    existing = [dict(section="executive",text="The paintings can move.",lines=[2],times=[140.])]
    panels[2]["text"] = existing[0]["text"]
    panels[3]["text"] = "The docket generates the transport permit."
    panels[70]["text"] = "Why are the lenders not using the docket?"
    for row,line in zip(notes,panels): row["text"]=line["text"]
    inventory = existing + [dict(section="discovery",text=panels[3]["text"],lines=[3],times=[210.])]
    def final_reader(stage,instruction,data):
        if stage=="reconcile":return {"main":[0],"detail":[],"investigate":[1]}
        if stage=="mechanisms":return {"keep":[1]}
        if stage=="bottom_line":return {}
        if stage=="open_inquiry":
            assert 70 in dict(data["source"])
            return {"questions":[dict(text="Why are lenders not using the docket?",lines=[70],quotes=["not using the docket"])]}
        assert stage=="verify" and data[0]["section"]=="question"
        return {"verdicts":[dict(id=0,supported=True,lines=[70])]}
    report=R.complete_brief(existing,inventory,notes,panels,final_reader,6300,[],dict(proposed=0,rejected=0,duplicates=0))
    assert [c["section"] for c in report]==["executive","discovery","question"]
    assert report[-1]["lines"]==[70]
    # Distinguish a source-supported suggested inquiry from attributing a question to a participant.
    def suggested(stage,instruction,data):
        if stage=="open_inquiry":
            return {"questions":[dict(text="Why are all lenders refusing permits?",lines=[70],quotes=[])]}
        if stage=="inquiry_basis":
            return dict(basis="Lender uptake of the docket is unclear.",question="What keeps lenders from using the docket?",
                        lines=[70],quotes=["not using the docket"])
        if stage=="inquiry_check":
            return {"supported":True,"lines":[70]}
        if stage=="verify":
            row=data[0]
            return {"verdicts":[dict(id=0,supported=row["section"]=="finding",lines=[70] if row["section"]=="finding" else [])]}
        return final_reader(stage,instruction,data)
    reviewed=R.complete_brief(existing,inventory,notes,panels,suggested,6300,[],dict(proposed=0,rejected=0,duplicates=0))
    assert reviewed[-1]["text"]=="What keeps lenders from using the docket?" and reviewed[-1]["origin"]=="editorial_question"
    def veto(stage,instruction,data):
        if stage=="inquiry_check":return {"supported":False,"lines":[]}
        return suggested(stage,instruction,data)
    rejected=R.complete_brief(existing,inventory,notes,panels,veto,6300,[],dict(proposed=0,rejected=0,duplicates=0))
    assert not any(c.get("origin")=="editorial_question" for c in rejected)
    # An observed use gap in a named mechanism can support a suggested inquiry.
    # A repeated final review keeps the earlier report and cannot add it twice.
    panels[3]["text"]="Museum Loan Desk generates the required transport permit."
    panels[70]["text"]="Some lenders are not using Museum Loan Desk. We do not know why."
    for row,line in zip(notes,panels):row["text"]=line["text"]
    base=[dict(section="discovery",text=panels[3]["text"],lines=[3],times=[210.])]
    def audit_usage(stage,instruction,data):
        if stage=="adoption_evidence":
            return dict(basis="Some lenders are not using Museum Office of Loans.",lines=[70,999])
        if stage=="verify":return {"verdicts":[dict(id=0,supported=True,lines=[70])]}
        if stage=="inquiry_check":return {"supported":True,"lines":[3,70]}
        raise AssertionError(stage)
    # Cross-domain subjects may be first encountered as an explicitly defined name.
    panels[3]["text"]="Museum Office of Loans (MOOL) generates a required transport permit."
    panels[70]["text"]="Some lenders are not using Museum Office of Loans. We do not know why."
    base[0]["text"]=panels[3]["text"]
    appendix=R.usage_inquiry(base,notes,panels,audit_usage,6300,[],dict(proposed=0,rejected=0,duplicates=0))
    assert len(appendix)==2 and appendix[1]["origin"]=="editorial_question"
    assert appendix[1]["text"]=="What factors affect adoption of Museum Office of Loans?" and 999 not in appendix[1]["lines"]
    assert R.usage_inquiry(appendix,notes,panels,lambda *a: (_ for _ in ()).throw(AssertionError()),6300,[],{})==appendix
    def rejected_inquiry(stage,instruction,data):
        if stage=="inquiry_check":return {"supported":False,"lines":[]}
        if stage=="inquiry_scope":return {}
        return audit_usage(stage,instruction,data)
    facts_only=R.usage_inquiry(base,notes,panels,rejected_inquiry,6300,[],dict(proposed=0,rejected=0,duplicates=0))
    assert facts_only[-1]["section"]=="finding" and not facts_only[-1]["text"].endswith("?")
    empty,_=fixture(["...", " "],["point","point"])
    assert not R.build([dict(lines=[0,1])],empty,lambda *args: (_ for _ in ()).throw(AssertionError()))["claims"]
    many,selected=fixture([f"Trial number {i} found a distinct equipment constraint." for i in range(1400)],
                          ["discovery"]*1400)
    sizes=[]
    def bounded(stage,instruction,data):
        sizes.append((stage,len(R.encode(data).encode())))
        if stage=="agenda":
            return {"topics":[dict(text="The trials identified equipment constraints.",lines=[data[0][0]])]}
        if stage=="assign":return {"assignments":[]}
        if stage=="agenda_reduce":
            return {"topics":[data[0]]}
        if stage=="brief":
            return {"brief":[dict(section="executive",text="The trials identified equipment constraints.",topics=[data[0][0]])]}
        if stage=="digest":
            return {"claims":[dict(text="The trial found equipment constraints.",lines=[data[0][0]])]}
        if stage in ("edit","consolidate"):
            return {"claims":[proposal("executive","The trials identified equipment constraints.",0)]}
        if stage=="focus":return {"claims":[]}
        if stage=="publish":
            return {"answers":[dict(lens=data["questions"][0][0],text="The trials identified equipment constraints.",
                                    refs=[data["findings"][0][0]],detail=[])]}
        if stage=="select":return {"selected":[]}
        if stage=="coverage":return {"additional":[]}
        return {"verdicts":[dict(id=e["id"],supported=True,lines=[e["source"][0][0]]) for e in data]}
    result=R.build(selected,many,bounded,limit=2000)
    assert result["claims"] and sum(stage=="digest" for stage,_ in sizes)>20
    assert all(size<6500 for _,size in sizes)
    assert not R.build(maintenance,water,lambda *args:{})["claims"]
    # A report editor may reorder related claims. Unsupported prose, omissions,
    # and an out-of-range source ID must never erase previously checked facts.
    facts = ["The office accepts online loan requests.", "The docket records each transfer.",
             "The museum still checks each form.", "The scanner was proposed for a trial."]
    gallery_lines, gallery_items = fixture(facts, ["point"] * 4)
    paper = [dict(text=t, section="executive", lines=[i], times=[gallery_lines[i]["t0"]])
             for i, t in enumerate(facts)]
    follow = dict(text="How often is the scanner used?", section="recommendation",
                  origin="editorial_question", lines=[3], times=[gallery_lines[3]["t0"]])
    rewrite = "The docket records transfers, and the office accepts online loan requests."
    def editor(stage, instruction, data):
        if stage == "copyedit":
            return {"brief":[{"ids":[3],"text":facts[3]}, {"ids":[0,1],"text":rewrite},
                             {"ids":[9],"text":"The museum has bought the scanner."}]}
        if stage == "copyedit_meaning":
            return {"equivalent":True}
        assert stage == "verify"
        return {"verdicts":[{"id":0,"supported":True,"lines":[0,1]}]}
    def edit_with(reviewer):
        return R.edit_front_page(paper+[follow], gallery_items, gallery_lines, reviewer, 6300, [],
                                 dict(proposed=0,rejected=0,duplicates=0))
    edited = edit_with(editor)
    assert [c["text"] for c in edited] == [facts[3],rewrite,facts[2],follow["text"]]
    assert edited[1]["lines"] == [0,1] and edited[-1] == follow
    for veto_stage in ("copyedit_meaning","verify"):
        def rejects(stage, instruction, data):
            if stage == veto_stage:
                return {"equivalent":False,"verdicts":[{"id":0,"supported":False,"lines":[]}]}
            return editor(stage, instruction, data)
        assert [c["text"] for c in edit_with(rejects)] == [facts[3],facts[0],facts[1],facts[2],follow["text"]]
    # A distribution brief for a food bank, with distinct evidence for uptake,
    # record upkeep and inspection. The proposed inquiry must retain both scopes.
    observations = ["Only the river site uses the Cold Cart.",
                    "Incomplete packing lists slow down loading.",
                    "Staff inspect each crate by hand.",
                    "Could photographs automate part of the crate inspection?",
                    "Which sites use the Cold Cart, and which use vans?"]
    raw, notes = fixture(observations, ["point"]*3+["question"]*2)
    def claim(i, section, **extra):
        return dict(text=observations[i], lines=[i], times=[raw[i]["t0"]], section=section, **extra)
    existing = [claim(2,"executive"), claim(3,"recommendation",origin="editorial_question"),
                claim(4,"recommendation",origin="editorial_question")]
    inv = [claim(i,"finding") for i in range(3)]
    combined = "Investigate whether photographs could automate crate inspection, which sites use the Cold Cart and, if uptake varies, why."
    def logistics(stage, instruction, data):
        if stage == "constraint_sources": return {"use":[0],"upkeep":[1],"validation":[2]}
        if stage == "constraint_fact":
            t=data["findings"][0]
            return {"text":t, "quotes":[t], "lines":[observations.index(t)]}
        if stage == "verify":
            k = observations.index(data[0]["claim"])
            return {"verdicts":[dict(id=0,supported=True,lines=[k])]}
        if stage == "constraint_overlap": return {"adds":True, "subsumed":[0]}
        if stage == "inquiry_pair": return {"work":0,"use":1,"name":"Cold Cart"}
        if stage == "paired_investigation": return {"text":combined}
        assert stage == "paired_investigation_check"
        return {"supported":True,"lines":[3,4]}
    def review_with(reply):
        return R.practical_review(existing, inv, notes, raw, reply, 6300, [],
                                  dict(proposed=0,rejected=0,duplicates=0))
    result = review_with(logistics)
    assert len(result)==2 and result[0]["lines"]==[0,1,2] and result[1]["lines"]==[3,4]
    assert result[1]["origin"]=="editorial_investigation" and result[1]["text"]==combined
    assert R.grouped({"claims":result})[-1][1]=="Suggested next investigation"
    def veto(stage, instruction, data):
        if stage == "constraint_fact":
            return {"text":"Ferries cause all the delays.", "lines":[0], "quotes":["invented source"]}
        if stage in ("paired_investigation_check","conditional_inquiry"): return {"supported":False,"lines":[]}
        return logistics(stage,instruction,data)
    assert review_with(veto)==existing
    def narrowed(stage, instruction, data):
        if stage == "paired_investigation_check": return {"supported":False,"lines":[]}
        if stage == "conditional_inquiry": return {"supported":True,"lines":[4]}
        return logistics(stage,instruction,data)
    restored = review_with(narrowed)[-1]
    assert all(observations[i] in restored["text"] for i in (3,4))
    assert restored["text"].endswith("If use of Cold Cart varies, investigate why.")
    def bad_pair(stage, instruction, data):
        if stage == "inquiry_pair": return {"work":0,"use":9,"name":"Cold Cart"}
        if stage == "constraint_sources": return {}
        return logistics(stage,instruction,data)
    assert review_with(bad_pair)==existing
    # The final review of a long meeting must keep every published claim in its own
    # section. Relabelling decisions, actions and questions as executive conclusions
    # would hide them from their headings and from the checks that guard them.
    stock, entries = fixture(["The group wants every loan to leave on time.",
                              "Seal inspection takes most of the week.",
                              "We agreed to inspect the seals before buying a pump.",
                              "Priya will contact the lender by Thursday.",
                              "Why are lenders not using the docket?"]
                             + [f"The panel catalog includes painting {i}." for i in range(75)],
                             ["point","point","decision","action","question"] + ["point"]*75)
    entries[3].update(owner="Priya",due="Thursday")
    texts = [stock[i]["text"] for i in range(5)]
    def published(i, section, **extra):
        return dict(section=section,text=texts[i],lines=[i],times=[stock[i]["t0"]],**extra)
    approved = [published(0,"executive"),published(1,"finding"),published(2,"decision"),
                published(3,"action",owner="Priya",due="Thursday"),published(4,"question")]
    def last_reader(stage,instruction,data):
        if stage=="reconcile":return {"main":[0],"detail":[],"investigate":[]}
        if stage=="mechanisms":return {"keep":[]}
        if stage=="bottom_line":return {}
        if stage=="open_inquiry":return {"questions":[]}
        raise AssertionError(stage)
    finished = R.complete_brief(copy.deepcopy(approved),copy.deepcopy(approved),entries,stock,last_reader,6300,[],
                                dict(proposed=0,rejected=0,duplicates=0))
    assert [(c["section"],c["text"]) for c in finished]==[(c["section"],c["text"]) for c in approved], \
        "complete_brief changed the section of a published claim"
    assert [(c.get("owner"),c.get("due")) for c in finished if c["section"]=="action"]==[("Priya","Thursday")]
    # Without a verified executive conclusion there is nothing to reconcile, and no
    # other claim may be promoted to fill the gap.
    unreviewed = [dict(c) for c in approved[1:]]
    assert R.complete_brief(unreviewed,unreviewed,entries,stock,
                            lambda *a: (_ for _ in ()).throw(AssertionError()),6300,[],{})==unreviewed
    # The same, end to end: build a long meeting's brief, then complete it.
    meeting, ledger = fixture([stock[0]["text"],"Seal inspection takes most of the week.",stock[2]["text"],
                               stock[3]["text"],stock[4]["text"]]
                              + [f"The panel catalog includes painting {i}." for i in range(75)],
                              ["point","point","decision","action","question"] + ["point"]*75)
    ledger[3].update(owner="Priya",due="Thursday")
    brief = [("executive",texts[0]),("finding",texts[1]),("decision","The group agreed to inspect the seals."),
             ("action",texts[3]),("question",texts[4])]
    def long_meeting(stage,instruction,data):
        if stage=="digest":return {"claims":[dict(text=row[2],lines=[row[0]]) for row in data]}
        if stage=="edit":return {"claims":[proposal(section,text,i) for i,(section,text) in enumerate(brief)]}
        if stage in ("coverage","select"):return {"additional":[],"selected":[]}
        if stage=="focus":return {"claims":[]}
        if stage=="agenda":return {"topics":[dict(text=text,lines=[i]) for i,(_,text) in enumerate(brief)]}
        if stage=="assign":return {"assignments":[]}
        if stage=="brief":return {"brief":[dict(section=section,text=text,topics=[i]) for i,(section,text) in enumerate(brief)]}
        if stage=="verify":
            return {"verdicts":[dict(id=e["id"],supported=True,lines=[r[0] for r in e["source"]]) for e in data]}
        return last_reader(stage,instruction,data)
    built = R.build(ledger,meeting,long_meeting)
    assert [key for key,_,_ in R.grouped(built)]==["executive","finding","decision","action","question"], built["claims"]
    built["claims"] = R.complete_brief(built["claims"],built["inventory"],ledger,meeting,long_meeting,6300,
                                       built["warnings"],built)
    assert [key for key,_,_ in R.grouped(built)]==["executive","finding","decision","action","question"], built["claims"]
    assert [(c["owner"],c["due"]) for c in built["claims"] if c["section"]=="action"]==[("Priya","Thursday")]
    print("Report contract, grounding, attribution, themes, normalization and long-input gates passed.")

if __name__=="__main__":
    main()
