# EN-069 impact survey: analysis code, version 1.0

Registered analysis for the Eden Openly survey "Who cannot switch?" (OSF registration https://osf.io/t3exb/, as amended by amendment 2).

Written and tested on simulated data before the survey opened. No real response was used to write or test it. It will be run unchanged on the real data; any change after the data are seen is reported as a deviation, with the reason.

| File | What it is |
|---|---|
| `analyse.py` | The analysis. Reads a LimeSurvey CSV export (question codes, answer codes) and writes the tables and `report.md`. |
| `simulate.py` | Makes an invented dataset in the same format, for testing. |
| `test_analyse.py` | 15 tests: outcome definitions, exclusions, Wilson intervals against published reference values, the small-group rule, and an automated subtraction check across 36 simulated samples. |
| `SIMULATED-report-example.md` | Example output from 400 invented responses. Every figure in it is invented. |

Run the tests with `python3 test_analyse.py` (Python 3.9 or later, standard library only).

Licence: CC BY 4.0. Contact: editor@edenopenly.com.

Preparation: Claude (Anthropic) drafted the code; every rule it applies was decided by the principal investigator and is set out in the registration.
