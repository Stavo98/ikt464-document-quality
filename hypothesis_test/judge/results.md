# Concreteness of the problems raised (full-text test, blinded LLM judge)

Judge: claude-opus-5, effort medium. 2413 of 2413 problems labelled.

Concrete = located and names a specific, checkable defect (see RUBRIC in judge_concreteness.py). Concrete and true = also present in the text as given. Per paper: papers with a valid reply in both versions; p = sign test over those papers.

Labels per judging model: claude-opus-5 2413 (a fallback model answers when the judge declines a request).

## All problems

| model | version | papers | problems | concrete | concrete per paper | concrete & true per paper | extraction artifacts | p (concrete per paper) |
|---|---|---|---|---|---|---|---|---|
| Ministral-3-8B-Instruct-2512-BF16 | full text + changed sentences | 21 | 193 | 63% | 5.76 | 1.95 | 20 | 0.041 |
| Ministral-3-8B-Instruct-2512-BF16 | final text only | 21 | 227 | 35% | 3.76 | 1.81 | 24 |  |
| Qwen3-14B | full text + changed sentences | 42 | 291 | 69% | 4.79 | 3.02 | 78 | 0.081 |
| Qwen3-14B | final text only | 42 | 363 | 39% | 3.33 | 2.62 | 63 |  |
| Qwen3-30B-A3B-Instruct-2507 | full text + changed sentences | 42 | 162 | 63% | 2.43 | 1.14 | 32 | 0.572 |
| Qwen3-30B-A3B-Instruct-2507 | final text only | 42 | 160 | 55% | 2.10 | 1.21 | 36 |  |
| Qwen3-4B-Instruct-2507 | full text + changed sentences | 42 | 121 | 45% | 1.29 | 0.67 | 18 | 0.229 |
| Qwen3-4B-Instruct-2507 | final text only | 42 | 109 | 34% | 0.88 | 0.52 | 14 |  |
| Qwen3-8B | full text + changed sentences | 42 | 77 | 38% | 0.69 | 0.24 | 7 | 0.210 |
| Qwen3-8B | final text only | 42 | 135 | 30% | 0.95 | 0.62 | 17 |  |
| granite-4.1-8b | full text + changed sentences | 42 | 218 | 39% | 2.00 | 0.38 | 10 | 0.003 |
| granite-4.1-8b | final text only | 42 | 185 | 15% | 0.67 | 0.31 | 15 |  |

## Without problems that may reveal the version

| model | version | papers | problems | concrete | concrete per paper | concrete & true per paper | extraction artifacts | p (concrete per paper) |
|---|---|---|---|---|---|---|---|---|
| Ministral-3-8B-Instruct-2512-BF16 | full text + changed sentences | 21 | 130 | 62% | 3.81 | 1.48 | 15 | 0.815 |
| Ministral-3-8B-Instruct-2512-BF16 | final text only | 21 | 220 | 35% | 3.62 | 1.81 | 24 |  |
| Qwen3-14B | full text + changed sentences | 42 | 270 | 69% | 4.40 | 2.88 | 75 | 0.017 |
| Qwen3-14B | final text only | 42 | 330 | 34% | 2.69 | 2.36 | 55 |  |
| Qwen3-30B-A3B-Instruct-2507 | full text + changed sentences | 42 | 136 | 62% | 2.02 | 0.98 | 28 | 0.711 |
| Qwen3-30B-A3B-Instruct-2507 | final text only | 42 | 147 | 56% | 1.95 | 1.19 | 34 |  |
| Qwen3-4B-Instruct-2507 | full text + changed sentences | 42 | 117 | 44% | 1.21 | 0.64 | 18 | 0.132 |
| Qwen3-4B-Instruct-2507 | final text only | 42 | 96 | 33% | 0.76 | 0.40 | 12 |  |
| Qwen3-8B | full text + changed sentences | 42 | 68 | 34% | 0.55 | 0.21 | 7 | 0.152 |
| Qwen3-8B | final text only | 42 | 131 | 28% | 0.88 | 0.60 | 17 |  |
| granite-4.1-8b | full text + changed sentences | 42 | 212 | 39% | 1.98 | 0.38 | 10 | 0.003 |
| granite-4.1-8b | final text only | 42 | 169 | 15% | 0.60 | 0.29 | 13 |  |

## Agreement with the human labels

80 problems labelled by hand (blind to the judge's labels). Cohen's kappa:

- **located:** kappa 0.23, raw agreement 86% (n = 80)
- **specific defect:** kappa 0.72, raw agreement 86% (n = 80)
- **concrete:** kappa 0.68, raw agreement 84% (n = 80)
- **true in text:** kappa 0.60, raw agreement 74% (n = 80)
