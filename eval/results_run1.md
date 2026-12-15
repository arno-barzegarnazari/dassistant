# Evaluation results

- Date: 2026-12-16 02:05
- Slides: sample_slides.pdf (66 slides)
- Request: 60 minutes, Undergraduate students, language en
- Model: gemma-3-4b-it-Q4_K_M at http://127.0.0.1:8080/v1
- Hardware: Acer laptop, 8GB RAM, CPU only

| Test | Result | What happened |
|---|---|---|
| 1. Full run | PASS | 60 of 60 minutes planned, 4 objectives, 1 exercise, 4 links, email prepared. TEST MODE: nothing was sent. The email was saved as 20261216-020548-640540.eml in runs/outbox. |
| 2. Grounding | PASS | 3 of 3 quotes were found in the slides (pass mark: half) |
| 3. Bad file | PASS | Message to the user: “I could not open this file. It looks damaged. Please export it again and retry.” |
| 4. Missing email | PASS | Message to the user: “There is no valid email address to send to.” |
| 5. Web search down | PASS | The run continues without links. Web search is not reachable right now (search: ConnectionError, search: ConnectionError, search: ConnectionError). |

## Time per step

| Step | Seconds | Tokens in | Tokens out | Note |
|---|---|---|---|---|
| understand | 185.1 | 1963 | 430 | 6 main ideas |
| goals | 64.8 | 360 | 276 |  |
| part 1: RAG Overview, Sparse Retrieval | 69.1 | 416 | 314 | slides 13, 15, 36, 57 |
| part 2: Dense Representations, Dual Encoder vs Cross-Attention | 63.2 | 470 | 274 | slides 17, 19, 21, 48 |
| part 3: REALM, Long Context & RAG | 70.0 | 418 | 273 | slides 19, 42, 61, 62 |
| exercise | 91.6 | 366 | 400 |  |
| review | 62.9 | 1146 | 129 | part 2: The explanation of BERT embeddings needs clarification. It states BERT converts words to vectors and the representation is obtained by averaging. This is an oversimplification.; part 3: The example regarding REALM is too simplistic. The explanation of the probabilistic model and single retri |
| rewrite part 2 | 68.6 | 511 | 271 | The explanation of BERT embeddings needs clarification. It states BERT converts words to vectors and the representation is obtained by averaging. This is an oversimplification. |
| rewrite part 3 | 81.3 | 454 | 341 | The example regarding REALM is too simplistic. The explanation of the probabilistic model and single retrieved document needs expansion to accurately represent the core concept of REALM. |
| research | 86.4 | 460 | 192 | 4 links chosen from 6 live results |
| email draft | 29.6 | 189 | 133 |  |
| **Total** | **872.6** | **6753** | **3033** | 11 model calls |

## Grounding check

| Claim | Source | Checked by code | Checked by me |
|---|---|---|---|
| Inverse document frequency (IDF) measures how rare the term is. | S13 | found | |
| Using pretrained BERT representations Using [CLS] token representation Averaging representations of input tokens. This way we hope that relevant queries and passages will get “similar” embeddings. | S19 | found | |
| Key idea: defining a probabilistic model with a single retrieved document as the single latent factor. | S42 | found | |
| AR-RAG: Autoregressive Retrieval Augmentation for Image Generation (arXiv): This paper introduces AR-RAG, a method for improving image generation by using nearest neighbor retrieval, which is a core concept in retrieval-augmented generation. | arxiv.org | found | |
| Nearest neighbor search (Wikipedia): Nearest neighbor search is a fundamental technique used in retrieval-augmented generation systems for finding relevant information. | en.wikipedia.org | found | |
