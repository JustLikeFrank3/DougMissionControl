"""A conversational acknowledgement cannot stand in for a missing write receipt."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile

with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    os.environ.update(MEMORY_OWNER_SOCKET=str(root/"absent"),DOUGLAS_OWNER="Casey",
                      MEMORY_ENTITIES="casey=casey",DOUGLAS_MEMORY_ROUTING="agentic")
    spec=importlib.util.spec_from_file_location("broker",Path(__file__).with_name("douglas_private_chat.py"))
    broker=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(broker)
    v=broker.load_runtime()
    v.TONE_FILE=os.devnull
    v.INSTR_DIR=str(root/"nothing")
    v.CAPS_ON=False
    v.switches_seen=lambda:None
    app=broker.OwnerConversation(v,directory=root/"owner",keep_history=True)
    def model(*args,**kwargs):
        if kwargs.get("response_schema"):
            return {"content":json.dumps({"operation":"reply","text":"Got it."})}
        return {"content":"Got it."}
    v.complete=model
    def ask(text,rid):
        return app.call({"op":"turn","via":"phone","text":text,"request_id":rid})
    assert "confirmed a change" in ask("Please remember that my scarf is plum.","missing-save-001")["text"]
    assert "confirmed a change" in ask("Forget what I told you about my scarf.","missing-delete-001")["text"]
    assert "confirmed a change" not in ask("Remember when we talked about the scarf?","recall-check-001")["text"]
    # A planner's 'reply' only routes the turn: Douglas writes it, with his whole persona.
    systems=[]
    def planner_replies(messages,*args,**kwargs):
        if kwargs.get("response_schema"):
            return {"content":json.dumps({"operation":"reply","text":"PLANNER WORDS"})}
        systems.append(messages[0]["content"])
        return {"content":"Evening. The kettle and I are both ready."}
    v.complete=planner_replies
    said=ask("Good evening, Douglas.","persona-reply-001")["text"]
    assert said=="Evening. The kettle and I are both ready." and "PLANNER WORDS" not in said,said
    assert systems and all("dry, deadpan, and quietly" in s for s in systems),systems
    def model_down(messages,*args,**kwargs):
        if kwargs.get("response_schema"):
            return {"content":json.dumps({"operation":"reply","text":"PLANNER WORDS"})}
        raise OSError("model server down")
    v.complete=model_down
    assert ask("Good evening again.","persona-reply-002")["text"]=="PLANNER WORDS"
    v.complete=model
    assert not v.explicit_save("He told me to remember that it was green.")
    assert not v.explicit_save("Do you remember that my scarf is plum?")
    # A count gathered on the way to a personal question can lead to another authorized lookup.
    v.complete=lambda *args,**kwargs:{"content":json.dumps({"scope":"speaker"})}
    reads=[]
    def profile(name,args,quiet=False):
        reads.append((name,args));return '{"items":[{"text":"Casey plays a reed organ."}]}'
    v.run_tool=profile
    assert "reed organ" in v.answer_from_inventory("What do you remember about me?","casey",3,[],[],
                                                    lambda messages:messages[-1]["content"])
    assert reads==[("memory_entities",{"action":"profile","entity":"casey"})]
    def identity_only(*args,**kwargs):
        if kwargs.get("response_schema"):return {"content":json.dumps({"scope":"assistant"})}
        return {"content":"I am Douglas."}
    v.complete=identity_only
    assert v.answer_from_inventory("What do you know about yourself?","casey",3,
                                   [{"role":"system","content":"You are Douglas."}],[],lambda _:"")=="I am Douglas."
    assert len(reads)==1
    v.TURN.speaker="casey"
    assert v.ground_knowledge_reply("I have three records on you. You play the lute.",{"profile_counts":{"casey":2}},[],[])=="I have 2 records on you. You play the lute."
    assert v.ground_knowledge_reply("I have three records on you from yesterday.",{"profile_counts":{"casey":2}},[],[]).endswith("three records on you from yesterday.")
    v.complete=lambda *args,**kwargs:{"content":"I have nothing on you."}
    assert "can’t reach" in v.ground_knowledge_reply("It is down so I have nothing on you.",{"ledger_unavailable":True},
                                                     [{"role":"system","content":"You are Douglas."}],[])
    app.volatile=True
    assert app.call({"op":"history"})["ephemeral"]
print("Missing receipts, conversational recall and temporary-turn indication passed.")
