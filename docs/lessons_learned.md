# Lessons learned

## Preserve the submitted value

I initially approached normalization as a way to make the data easier to use. The more important lesson was that a normalized value needs a visible relationship to its source. I kept the raw sample unchanged and wrote original and normalized values into traceability. The tradeoff is more data and documentation, but a reviewer can explain every mapping.

## Unknown is a real state

Boolean conversion exposed the clearest risk in the first implementation. Treating an unrecognized value as true would manufacture an affirmative fact. I changed the rule so missing or unsupported input becomes null, creates a finding, and requires review. This produces more exceptions, but they are honest exceptions.

## Relationships require context

A duplicate target can appear after the referencing row. Validating sequentially made the answer depend on file order, so I moved identity and reference checks to the complete batch. That needs more memory than a one-pass check, but it gives the same answer for the same set of records in any order.

## Keep valid and questionable records separate

Rejecting bad rows entirely would hide information; placing them in a strict table would weaken its meaning. I retained every row in the all-intake table and created separate valid and review surfaces. The design adds database structure, but it lets analysts investigate exceptions without reporting them as clean truth.

## Count issues by identity, not wording

The same underlying defect can appear during normalization and validation with slightly different messages. I used a stable finding identity and retained stage observations separately. This keeps issue totals consistent while preserving enough detail to debug the pipeline.

## Share rules across interfaces

It would have been easy to implement the API as a second validator. I kept FastAPI as a thin adapter over the batch workflow's core rules. This reduces duplication, though it also means a change to the shared core must be checked across file, API, OpenAPI, and Postman representations.

## Rebuild the evidence

A generated report can look current when it is not. I added a check that rebuilds controlled artifacts and compares them with the repository versions, followed by reconciliation across Python, SQLite, SQL, and reports. The extra validation takes time, but it makes a passing result much more useful than a manually updated summary.

## Keep uncertainty visible

A workflow becomes more trustworthy when uncertainty stays visible and every reported result can be traced back to its source and rule. If I extended the project, I would add configurable rule profiles, reviewer dispositions, and testing over larger synthetic batches.
