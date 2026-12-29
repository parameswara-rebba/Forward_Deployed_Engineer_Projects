import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Fake

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import assistant  # noqa: E402


class FakeClaude:
    """Stands in for the Anthropic client, so the tests need no key or network."""

    def __init__(self, *blocks, stop_reason="end_turn"):
        self.requests = []
        self.reply = Fake(stop_reason=stop_reason, content=list(blocks))
        self.beta = Fake(messages=self)

    def create(self, **request):
        self.requests.append(request)
        return self.reply


def text(words, *cited):
    return Fake(type="text", text=words, citations=[Fake(document_index=i) for i in cited] or None)


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = assistant.main(list(args))
    return code, out.getvalue(), err.getvalue()


class AssistantTest(unittest.TestCase):
    def setUp(self):
        self.sections = assistant.load_sections(ROOT / "docs")

    def ask_claude(self, client, question="Can I return a helmet?"):
        return assistant.answer_with_claude(question, self.sections, client)

    def test_every_known_question_passes(self):
        code, out, _ = run("--check", str(ROOT / "questions.json"))
        self.assertEqual(code, 0, out)

    def test_quoted_answer_names_its_source(self):
        code, out, _ = run("Can I return a helmet?")
        self.assertEqual(code, 0)
        self.assertIn("safety seal", out)
        self.assertIn("Source: returns.md > Items we cannot take back", out)

    def test_off_topic_and_empty_questions_go_to_a_person(self):
        for question in ("What is the capital of France?", "the", "???"):
            answer = assistant.answer_by_quoting(question, self.sections)
            self.assertEqual((answer.text, answer.sources), (assistant.HANDOFF, []), question)

    def test_a_failed_check_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "questions.json"
            path.write_text('[{"question": "Can I return a helmet?", "source": null}]', "utf-8")
            code, out, _ = run("--check", str(path))
        self.assertEqual(code, 1)
        self.assertIn("0 of 1 passed", out)

    def test_a_folder_with_no_documents_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            code, _, err = run("Any question?", "--docs", folder)
        self.assertEqual(code, 1)
        self.assertIn("no .md files", err)

    def test_claude_gets_the_best_section_first_and_its_sources_are_listed_once(self):
        client = FakeClaude(
            Fake(type="thinking"), text("Not once the seal is broken", 0), text(".", 0)
        )
        answer = self.ask_claude(client)
        self.assertEqual(answer.text, "Not once the seal is broken.")
        self.assertEqual(answer.sources, ["returns.md > Items we cannot take back"])
        content = client.requests[0]["messages"][0]["content"]
        self.assertIn("safety seal", content[0]["source"]["data"])
        self.assertEqual(content[-1]["text"], "Can I return a helmet?")

    def test_claude_answers_that_cannot_be_trusted_go_to_a_person(self):
        clients = {
            "nothing cited": FakeClaude(text("Yes, any time.")),
            "no answer": FakeClaude(text("NO_ANSWER")),
            "declined": FakeClaude(stop_reason="refusal"),
            "cut off": FakeClaude(text("You can", 0), stop_reason="max_tokens"),
        }
        for name, client in clients.items():
            with self.subTest(name):
                self.assertEqual(self.ask_claude(client).text, assistant.HANDOFF)

    def test_claude_is_not_called_when_nothing_matches(self):
        client = FakeClaude()
        self.assertEqual(self.ask_claude(client, "Capital of France?").sources, [])
        self.assertEqual(client.requests, [])


if __name__ == "__main__":
    unittest.main()
