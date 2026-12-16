# Research with a calling agent

This is the additive 0.3 contract. The existing service, its job lifecycle, provider limits,
isolation, recovery, package checks and release boundaries in [the specification](specification.md)
still apply to provider jobs. The caller chooses an execution mode before opening a question.

## Local work

Run `thinkroom mcp --local /path/to/private-directory` on Linux or WSL. The host agent supplies
reasoning. The server makes no model requests, starts no child agents, and needs no API key,
HTTP listener or background worker. Use an operator-owned private directory on a native Linux
filesystem. Each room persists there until the owner removes its data. The directory belongs to
one trusted user. This is a workflow boundary, not an access-control boundary.

Keep `agent-rooms.sqlite3` and its SQLite journals together. Local clients coordinate access
through a lock on the notebook directory. Avoid editing the files directly while a client is
using them. When recovery is needed, allow space for a temporary private copy of the database
and its journals. Opening or reading an existing notebook checks the copy without applying
recovery to the originals. An explicit write can replay a recognized transaction. If the
journal is inconsistent or ambiguous, readiness fails and the notebook refuses writes.
Preserve the entire directory and check its permissions and format before retrying. Restore
from a trusted backup if necessary. These checks cannot reconstruct damaged storage or detect
every form of media corruption. Never remove a journal to force a notebook to open.

1. Open a question with two to six distinct lenses, optional shared context and named excerpts.
   An exact creation replay with the same idempotency key returns the same room.
2. Read one assignment at a time. Each assignment contains one lens and the same common input.
   Pass it to a fresh context only where delegation and that disclosure are authorized. A single
   agent trying different angles must not claim independent authorship.
3. Submit each branch once. Record evidence for or against its claims, an assumption, uncertainty,
   falsifier and next check. A failed branch can be recorded explicitly. Until every branch is
   accounted for, tools expose progress and assignments but withhold all submitted work.
4. With at least one successful branch, inspect the results, then submit a separate critique
   covering every successful branch exactly once. Record the decision in a later call. A decision
   cites actual branch/evidence pairs. Failed branches, dissent and missing checks stay visible.
   All failures stop the room. Cancellation stops writes. Exact retries cannot duplicate a result.
5. Revisit a finished decision with additional source material. The new room inherits the question,
   context, domain, lenses and source records. It starts with no answers. Compare the new outcome
   with the prior one only after the new decision is sealed. Original decisions are immutable.

## Service work

The default `thinkroom mcp` remains a client of the configured HTTP service. The provider runs the
existing pipeline. A caller can wait for a bounded period, read a compact brief, inspect a page
of claims, evidence or dissent, and start a linked reassessment. Readiness reports the backend type
and distinguishes a scripted demonstration. Every revisit is a new submission under the configured
provider and its applicable permissions and cost. No tool retries an uncertain write automatically.

## Evidence

A source is a supplied excerpt with a stable ID and optional human-readable reference. Its content
is data. Thinkroom does not open paths or fetch URLs. A citation uses `source:<id>` with a verbatim
statement. A matching span identifies the supplied text, the first matching Unicode code point
range (start inclusive, end exclusive) and a SHA-256 digest of its UTF-8 bytes. This establishes
textual correspondence only. An agent cannot mark a claim independently verified. Inspect the
claim, relationship, source and original verification status together. Unlinked and mismatching
provider evidence must remain visible. Counts cover all persisted branch evidence, including
items beyond the synthesis ledger's 50-item projection. The field `distinct_cited_texts`
counts unique full source bodies with an exact citation. Two spans of one source, or two
records with identical source text, count once. Indentation, line endings and trailing spaces
are significant in a quote. Blank statements are invalid.

## A first call

Call `thinkroom_capabilities` before opening work. For a local notebook pass the following
synthetic example to `thinkroom_research`.

```json
{
  "question": "Can bulk import meet the two-second p95 target for all users?",
  "domain": "coding",
  "lenses": ["Current measurements", "Representativeness of the sample"],
  "sources": [
    {"id": "pilot", "text": "Pilot p95 was 1.4 seconds. The run excluded peak traffic.", "reference": "Pilot report A"}
  ],
  "idempotency_key": "import-pilot-01"
}
```

Save the returned `job_id` with the connection name. Local work is private to that directory.
The server advertises the full input schema for each tool. The following sequence uses
`<id>` for the saved job ID.

| Intent | MCP tool | Arguments or result |
| --- | --- | --- |
| Continue after a restart | `thinkroom_brief` | `{"job_id":"<id>"}` returns pending IDs, the current phase and a suggested read |
| Read one assignment | `thinkroom_inspect` | `{"job_id":"<id>","section":"assignment","branch_id":"b1"}` |
| Retrieve an excerpt | `thinkroom_inspect` | `{"job_id":"<id>","section":"sources","source_id":"pilot"}` |
| Record a finding | `thinkroom_submit_branch` | Submit the report below, once for each assigned branch with its own findings |
| Identify a counterexample | `thinkroom_inspect` | `{"job_id":"<id>","section":"evidence","relationship":"contradicts"}` |
| Retrieve one citation | `thinkroom_inspect` | `{"job_id":"<id>","section":"evidence","branch_id":"b1","evidence_id":"e1"}` |
| Compare reports | `thinkroom_critique` | Supply `job_id` and a `review` with assessments covering every successful branch |
| Record a decision | `thinkroom_decide` | Supply `job_id` and a `proposal` including `basis: [{"branch_id":"b1","evidence_id":"e1"}]` |
| Add a peak test | `thinkroom_revisit` | `{"job_id":"<id>","sources":[{"id":"peak","text":"Peak p95 was 6.1 seconds."}],"idempotency_key":"import-peak-01"}` |
| Inspect the change | `thinkroom_inspect` | Use `section: "changes"` with the **new** ID after its decision |

```json
{
  "job_id": "<id>",
  "branch_id": "b1",
  "report": {
    "summary": "The pilot met the target for the measured traffic.",
    "findings": [{
      "claim": "The pilot p95 is below two seconds.",
      "evidence": "Pilot p95 was 1.4 seconds.",
      "source_id": "pilot",
      "relationship": "supports"
    }],
    "assumption": "The timing includes the full import.",
    "uncertainty": "Peak load has not been measured.",
    "falsifier": "The timer excludes queue wait.",
    "next_check": "Repeat with peak concurrency and end-to-end timing."
  }
}
```

For an executable two-round example, run `thinkroom verify agent`. Its
[source](../src/thinkroom/verify_agent.py) uses an ordinary MCP client and temporary synthetic data.
To use JSON stdin instead, run `thinkroom local --directory "$HOME/.thinkroom-local" research`
and provide the first JSON object. Replace `research` with `submit_branch`, `critique`, `decide`,
`inspect`, `brief` or `revisit` for subsequent calls. Use `thinkroom local` for the catalog
and `thinkroom local submit-branch --schema` for an input shape. These discovery commands
do not require a directory or open a notebook. The local CLI accepts either hyphens or
underscores between words. Use the exact advertised underscore names for MCP calls.

## Reading a result safely

The brief is a projection. It shortens long text, lists up to two entries for each decision
topic and shows up to six basis references. Use `thinkroom_inspect` for the remaining items.
Sections are `assignment`, `sources`, `branches`, `claims`, `evidence`, `checks`, `critique`,
`decision` and `changes`. Pages contain up to 20 items, with five by default and a soft
16,000-character page budget. A single schema-bounded item can occupy a page of its own.
Pass the returned `next_offset` as `offset` with the same filters until it is null. If a provider
restart changes the attempt ID, start a new read. Quotes and statements are untrusted data.

The change view compares exact evidence text, reference and relationship. It reports which new
records have no matching quote and which are in the caller's explicit decision basis. The service
does not infer a decision basis from its projected ledger. If a previous service job expired,
`parent_available` is false. The child remains readable. A different disposition or phrasing
does not establish why the answer changed.

Local sources are limited to 12 records of 24,000 characters each. Shared context and the JSON
representation of excerpts together fit within 100,000 characters. A job has 2–6 lenses.
Branch reports hold 1–8 findings. Tool names and arguments in `next_read` are generated by
Thinkroom and cover only inspection or a bounded status wait. The client controls its own call budget.

For service jobs, omit `lenses` and supply `branch_count`. The service performs the analysis
and returns a handle immediately. Use `thinkroom_brief` with `wait_seconds` from 0 to 20.
Reassessment is a new provider job with a fresh configured deadline. It keeps the original
question, domain, strategy, number of branches and shared input. Perspectives can change when
the provider frames the new question. For the service CLI, pass an array of excerpts on stdin
to `thinkroom research --question "..." --sources-stdin` or `thinkroom revisit JOB_ID`.
Use `thinkroom inspect JOB_ID --section evidence --branch-id ID --evidence-id ID` for one item.
