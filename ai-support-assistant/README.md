# AI support assistant

## The scenario

Brightwater Bikes, a fictional customer, gets the same delivery, returns, and
warranty questions every day. They want an assistant that answers from their own
documents, shows where each answer came from, and hands over to a person instead
of guessing.

## What it does

1. Splits the customer's documents in `docs/` into sections.
2. Finds the sections that best match the question.
3. Answers with the source, or hands the question to a person.

It has two ways to answer:

| Mode | How it answers | Needs |
| --- | --- | --- |
| Default | Quotes the best matching section word for word | Python 3.9 or later |
| `--claude` | Claude writes a short answer from the best matching sections | Python 3.10 or later, a Claude API account |

The default mode matches words, not meaning. "Can I return a bike?" finds the
right section, but "Can I send back a bike?" quotes the wrong one.

## Run it

From this folder:

```
python assistant.py "Can I return a helmet?"
```

```
Helmets cannot be returned once the safety seal is broken. Gift cards and custom-built bikes cannot be returned.
Source: returns.md > Items we cannot take back
```

Ask something the documents don't cover, such as `"Do you sell scooters?"`, and
it hands over to a person.

## Check it before go-live

`questions.json` holds questions agreed with the customer, and the section that
should answer each one. `null` means a person should answer.

```
python assistant.py --check questions.json
```

It prints `10 of 10 passed.` Add real questions from the customer's inbox to
find the gaps. Add `--claude` to run the same check on Claude's answers.

The check looks at which section was used. Read the answers themselves too.

## Use Claude

Each question is one paid API call, and it sends the question and the matching
sections to Anthropic. The model used here, Claude Opus 5.6, needs 30-day data
retention, so agree that with the customer first.

```
python -m pip install -r requirements.txt
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python assistant.py "Can I send back a bike?" --claude
```

If the install fails in an MSYS2 terminal, it is probably using MSYS2's own
Python, which can't use the ready-built Windows packages. Install Python from
python.org and use `py` in place of `python`.

An answer that cites none of the documents is never shown. The question goes to
a person instead.

## Run the tests

```
python -m unittest discover tests
```

They use a stand-in for Claude, so they need no key and cost nothing.

## Use another customer's documents

Put their Markdown files in a folder, with a `##` heading for each topic:

```
python assistant.py "Your question" --docs path/to/folder
```

## Ideas for extending it

- Search by meaning, using embeddings, so "send back" finds "return".
- Save the questions that went to a person, to show which documents are missing.
- Put it behind a small web page or a Slack command.
