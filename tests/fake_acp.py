"""Un agente ACP de mentira para las pruebas: sin red ni IA. Lo que hace depende del texto del mensaje."""
import json
import os
import sys
from pathlib import Path

MODELS = [{"value": "fake/default", "name": "Por defecto"},
          {"value": "opencode/deepseek-v4.1-flash-free", "name": "DeepSeek de mentira"}]
model = "fake/default"
log = open(sys.argv[sys.argv.index("--log") + 1], "a") if "--log" in sys.argv else None  # noqa: SIM115


def send(message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def read():
    line = sys.stdin.readline()
    if not line:
        sys.exit(0)
    message = json.loads(line)
    if log:
        log.write(line)
        log.flush()
    return message


def update(**fields):
    send({"method": "session/update", "params": {"sessionId": "s1", "update": fields}})


def options():
    return {"configOptions": [{"id": "model", "currentValue": model, "options": MODELS}]}


print("ruido de la shell al arrancar", flush=True)
while True:
    message = read()
    method, ident = message.get("method"), message.get("id")
    if method == "initialize":
        send({"id": ident, "result": {"protocolVersion": 1, "agentCapabilities": {"promptCapabilities": {"image": True}}}})
    elif method == "session/new":
        send({"id": ident, "result": {"sessionId": "s1", **options()}})
    elif method == "session/set_config_option":
        if message["params"]["value"] in [m["value"] for m in MODELS]:
            model = message["params"]["value"]
        send({"id": ident, "result": options()})
    elif method == "session/prompt":
        text = message["params"]["prompt"][0]["text"]
        if "muere" in text:
            print("fallo simulado", file=sys.stderr, flush=True)
            sys.exit(3)
        if "sin cuota" in text:   # como OpenCode: solo lo deja en su registro y no contesta
            log_file = Path(os.environ["XDG_DATA_HOME"]) / "opencode" / "log" / "opencode.log"
            log_file.parent.mkdir(parents=True, exist_ok=True)
            with log_file.open("a") as out:
                out.write(f"level=INFO run=ab12 message=\"location services booted\" directory={os.getcwd()} x=1\n")
                out.write('level=ERROR run=ab12 message="Failed to drain Session" cause="AI.Error: Free usage limit '
                          'reached."\n')
            continue
        update(sessionUpdate="agent_thought_chunk", content={"type": "text", "text": "pienso"})
        stop = "end_turn"
        if text.startswith("Traduce al español") and "permiso" not in text.split("\n\n", 1)[1]:
            record = json.loads(text.split("\n\n", 1)[1])   # «traduce» a mayúsculas
            record = [value.upper() for _label, value in record]
            update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": json.dumps(record)})
            send({"id": ident, "result": {"stopReason": stop}})
            continue
        if "permiso" in (text.split("\n\n", 1)[1] if text.startswith("Traduce") else text):
            call = {"toolCallId": "t1", "kind": "execute", "title": "touch x", "rawInput": {"command": "touch x"}}
            update(sessionUpdate="tool_call", status="pending", **call)
            send({"id": 900, "method": "session/request_permission", "params": {"sessionId": "s1", "toolCall": call,
                  "options": [{"optionId": "once", "name": "Allow once", "kind": "allow_once"},
                              {"optionId": "no", "name": "Reject", "kind": "reject_once"}]}})
            while True:
                answer = read()
                if answer.get("id") == 900:
                    break
            outcome = answer["result"]["outcome"]
            allowed = outcome.get("optionId") == "once"
            update(sessionUpdate="tool_call_update", toolCallId="t1", status="completed" if allowed else "failed")
            stop = "end_turn" if allowed else "cancelled"
        if stop == "end_turn":
            table = "\n\n| Dato | Valor |\n|---|---|\n| **Editorial** | Forum / Planeta DeAgostini, edición en español de 1997 |\n"
            for piece in ("**Alf** nº 1", " <de> `Forum`", *([table] if "identifica" in text else [])):
                update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": piece})
        send({"id": ident, "result": {"stopReason": stop}})
    elif method == "otra":
        send({"id": ident, "result": {}})
