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
    assert not v.explicit_save("He told me to remember that it was green.")
    assert not v.explicit_save("Do you remember that my scarf is plum?")
    app.volatile=True
    assert app.call({"op":"history"})["ephemeral"]
print("Missing receipts, conversational recall and temporary-turn indication passed.")
