"""Creates simple additions for the fake systems.

They check the service, not an AI system. The task is so easy that a
fake system is wrong only on purpose.
"""

from evaluator.storage import Case, CaseInput, CaseKey
from generator.common import Split, company_name, rng_for

SCENARIO = 3
SPLIT = Split("demo", 450, 1)
QUESTION = 'Add the numbers. Answer format: {"sum": number}'


def generate() -> list[Case]:
    """Create all cases."""
    cases = []
    for number in range(SPLIT.cases):
        numbers = [int(value) for value in rng_for(SCENARIO, SPLIT, number).integers(1, 100, 3)]
        case_id = f"s{SPLIT.number}-{number:04d}"
        key = CaseKey(
            case_id=case_id,
            company=company_name(SCENARIO, SPLIT, number),
            question=QUESTION,
            answer={"sum": sum(numbers)},
        )
        cases.append(Case(CaseInput(case_id=case_id, data={"numbers": numbers}), key))
    return cases
