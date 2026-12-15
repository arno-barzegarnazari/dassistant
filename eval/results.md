# Evaluation results

- Date: 2026-12-16 02:36
- Slides: sample_slides.pdf (66 slides)
- Request: 60 minutes, Undergraduate students, language en
- Model: gemma-3-4b-it-Q4_K_M at http://127.0.0.1:8080/v1
- Hardware: Acer laptop, 8GB RAM, CPU only

| Test | Result | What happened |
|---|---|---|
| 1. Full run | PASS | 60 of 60 minutes planned, 4 objectives, 1 exercise, 4 links, email prepared. TEST MODE: nothing was sent. The email was saved as 20261216-023652-041196.eml in runs/outbox. |
| 2. Grounding | PASS | 3 of 3 quotes were found in the slides (pass mark: half) |
| 3. Bad file | PASS | Message to the user: “I could not open this file. It looks damaged. Please export it again and retry.” |
| 4. Missing email | PASS | Message to the user: “There is no valid email address to send to.” |
| 5. Web search down | PASS | The run continues without links. Web search is not reachable right now (search: ConnectionError, search: ConnectionError, search: ConnectionError). |

## Time per step

| Step | Seconds | Tokens in | Tokens out | Note |
|---|---|---|---|---|
| understand | 194.7 | 1963 | 442 | 6 main ideas |
| goals | 76.7 | 368 | 324 |  |
| part 1: RAG Overview, Sparse Retrieval | 123.3 | 335 | 273 | slides 3, 8, 13, 15 |
| part 2: Dense Representations, Dual Encoder vs Cross-Attention | 147.6 | 478 | 300 | slides 17, 19, 21, 48 |
| part 3: REALM, RETRO | 113.5 | 591 | 318 | slides 42, 44, 50, 51 |
| exercise | 118.2 | 403 | 421 |  |
| review | 58.7 | 1200 | 78 | part 3: The example for REALM and RETRO is too simplistic. The explanation of how the model learns to increase the likelihood of predicting ‘Paris’ needs more detail. |
| rewrite part 3 | 112.9 | 626 | 367 | The example for REALM and RETRO is too simplistic. The explanation of how the model learns to increase the likelihood of predicting ‘Paris’ needs more detail. |
| research | 95.0 | 695 | 217 | 4 links chosen from 10 live results |
| email draft | 30.6 | 210 | 136 |  |
| **Total** | **1071.2** | **6869** | **2876** | 10 model calls |

## Grounding check

| Claim | Source | Checked by code | Checked by me |
|---|---|---|---|
| Inverse document frequency (IDF) measures how rare the term is. Occurrences of rare terms are given more weight. | S13 | found | correct |
| Using pretrained BERT representations Using [CLS] token representation Averaging representations of input tokens. This way we hope that relevant queries and passages will get ‘similar’ embeddings. | S19 | found | correct | 
| Each entry is a (k, v) pair, where k and v are 64-token-long chunks following next to each other in some document. | S50 | found | correct |
| Biolab at TREC 2026 RAG Track: Evidence Preparation and Generator Choice After Retrieval (arXiv): This paper details the requirements of the TREC RAG 2026 track, which involves persona-rich narratives and whole web document retrieval, directly informing the class content. | arxiv.org | found | partly correct: real paper, but too specialized for this class |
| Best Practices for Distilling Large Language Models into BERT for Web Search Ranking (arXiv): This paper discusses the use of LLMs for zero-shot relevance ranking, providing a foundational understanding of how retrieval is used in RAG systems. | arxiv.org | found | partly correct: about web search ranking, not RAG |
