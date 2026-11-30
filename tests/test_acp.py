import json
import queue
import sys
from pathlib import Path

import pytest

from comic_identify.acp import AcpClient, panel_command, prompt_content, select_options
from comic_identify.chatmarkup import Table, Text, blocks, markup

FAKE = Path(__file__).with_name("fake_acp.py")


class Agent:
    """El cliente real contra el agente de mentira; los avisos van a una cola."""

    def __init__(self, tmp_path):
        self.events = queue.Queue()
        self.log = tmp_path / "recibido.log"
        self.client = AcpClient([sys.executable, str(FAKE), "--log", str(self.log)], tmp_path,
                                lambda u: self.events.put(("update", u)),
                                lambda i, p: self.events.put(("permission", i, p)),
                                lambda d: self.events.put(("exit", d)), login_shell=False)
        self.client.start(lambda problem: self.events.put(("ready", problem)))
        assert self.next("ready") == ("ready", "")

    def next(self, kind):
        while True:
            event = self.events.get(timeout=10)
            if event[0] == kind:
                return event

    def ask(self, text):
        self.client.prompt(prompt_content(text), lambda stop, problem: self.events.put(("done", stop, problem)))

    def received(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]


@pytest.fixture
def agent(tmp_path):
    made = Agent(tmp_path)
    yield made
    made.client.close()
    assert made.client.process.poll() is not None


def test_a_session_streams_the_answer_and_the_model_is_only_changed_if_confirmed(agent):
    assert agent.client.image_capable and agent.client.current("model") == "fake/default"
    for value, accepted in (("opencode/deepseek-v4.1-flash-free", True), ("no/existe", False)):
        agent.client.set_option("model", value, lambda problem: agent.events.put(("set", problem)))
        assert (agent.next("set")[1] == "") is accepted
    assert agent.client.current("model") == "opencode/deepseek-v4.1-flash-free"
    agent.ask("hola")
    assert agent.next("update")[1]["sessionUpdate"] == "agent_thought_chunk"
    assert [agent.next("update")[1]["content"]["text"] for _n in range(2)] == ["**Alf** nº 1", " <de> `Forum`"]
    assert agent.next("done") == ("done", "end_turn", "")


@pytest.mark.parametrize(("choice", "stop"), [("once", "end_turn"), ("no", "cancelled"), (None, "cancelled")])
def test_every_permission_request_reaches_the_caller_and_only_its_answer_is_sent(agent, choice, stop):
    agent.ask("pide permiso")
    _kind, ident, params = agent.next("permission")
    assert params["toolCall"]["rawInput"] == {"command": "touch x"}
    assert not any(m.get("id") == ident for m in agent.received())   # nada se contesta solo
    agent.client.answer_permission(ident, choice)
    agent.client.answer_permission(ident, "once")                   # solo vale la primera respuesta
    assert agent.next("done")[1] == stop
    answers = [m["result"]["outcome"] for m in agent.received() if m.get("id") == ident]
    assert answers == [{"outcome": "selected", "optionId": choice} if choice else {"outcome": "cancelled"}]


def test_cancelling_answers_pending_permissions_without_deciding(agent):
    agent.ask("pide permiso")
    ident = agent.next("permission")[1]
    agent.client.cancel()
    assert agent.next("done")[1] == "cancelled"
    sent = agent.received()
    assert any(m.get("method") == "session/cancel" for m in sent)
    assert [m["result"]["outcome"] for m in sent if m.get("id") == ident] == [{"outcome": "cancelled"}]


def test_a_dead_agent_fails_the_pending_request_with_what_it_said(agent):
    agent.ask("muere")
    assert "fallo simulado" in agent.next("done")[2]
    assert "fallo simulado" in agent.next("exit")[1]


def test_only_opencode_has_a_panel_and_the_cover_travels_with_the_first_message(tmp_path):
    assert panel_command(["opencode", "--prompt", "x"]) == ["opencode", "acp"]
    assert panel_command(["/home/u/.opencode/bin/opencode"]) == ["/home/u/.opencode/bin/opencode", "acp"]
    assert panel_command(["claude", "x"]) is None and panel_command([]) is None
    cover = tmp_path / "portada.jpg"
    cover.write_bytes(b"img")
    assert [b["type"] for b in prompt_content("t", cover, True)] == ["text", "resource_link", "image"]
    assert [b["type"] for b in prompt_content("t", cover, False)] == ["text", "resource_link"]
    grouped = {"options": [{"name": "g", "options": [{"value": "a", "name": "A"}]}, {"value": "b"}]}
    assert select_options(grouped) == [("a", "A"), ("b", "b")]


def test_the_answer_markdown_is_escaped_and_never_leaves_tags_open():
    assert markup("## Título\n- **Alf** <1> & `x<y>`") == "<b>Título</b>\n• <b>Alf</b> &lt;1&gt; &amp; <tt>x&lt;y&gt;</tt>"
    assert markup("a **medias") == "a **medias"
    assert markup("```\nif a < b:") == "<tt>if a &lt; b:</tt>"
    assert markup("ver https://x.com/a?b=1&c=2.") == (
        'ver <a href="https://x.com/a?b=1&amp;c=2" title="https://x.com/a?b=1&amp;c=2">https://x.com/a?b=1&amp;c=2</a>.')
    assert '<a href="https://a.es"' in markup("[web](https://a.es)")
    assert markup("[mal](javascript:alert(1))") == "[mal](javascript:alert(1))"


def test_bold_may_hold_italics_and_a_loose_asterisk_is_not_italics():
    assert markup("**Es *Legends* #1** de *DC*") == "<b>Es <i>Legends</i> #1</b> de <i>DC</i>"
    assert markup("2 * 3 * 4 y a*b*c") == "2 * 3 * 4 y a*b*c"


def test_tables_become_rows_and_columns_with_the_format_inside_each_cell():
    text = "Antes\n\n| Dato | Valor |\n|---|:--:|\n| **Título** | *Dark Claw* <1> |\n| Orden | `a | b` y c \\| d |\n| Corta |\n\nDespués"
    before, table, after = blocks(text)
    assert (before, after) == (Text("Antes"), Text("Después"))
    assert table == Table(("Dato", "Valor"), (("<b>Título</b>", "<i>Dark Claw</i> &lt;1&gt;"),
                                             ("Orden", "<tt>a | b</tt> y c | d"), ("Corta", "")))


def test_a_table_that_is_still_arriving_or_is_code_stays_as_text():
    assert [type(b) for b in blocks("| Dato | Valor |")] == [Text]
    assert [type(b) for b in blocks("| Dato | Valor |\n|---|---|")] == [Table]
    assert [type(b) for b in blocks("```\n| a | b |\n|---|---|\n```")] == [Text]
    pieces = "x\n| a |\n|---|\n| 1 |\n"
    for end in range(len(pieces) + 1):   # llegue por donde llegue cortada, no falla
        blocks(pieces[:end])
