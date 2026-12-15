# Retrieval Augmented Generation

**Audience:** Undergraduate students  
**Duration:** 60 min  
**Slides:** sample_slides.pdf

## Summary
This lecture introduces Retrieval Augmented Generation (RAG), a technique that combines large language models with external knowledge retrieval. It explores the challenges of retrieval, various retrieval methods like sparse and dense representations, and how RAG architectures are built. The lecture concludes with a look at advanced RAG techniques and their application to long contexts.

## Concept map
- **RAG Overview**: RAG combines a language model with a retrieval system to improve generation quality by grounding responses in retrieved information. [S2, S3, S8]
- **Sparse Retrieval**: Sparse retrieval methods, such as TF-IDF and BM25, use term frequency and inverse document frequency to identify relevant documents based on keyword matching. [S11, S14, S16]
- **Dense Representations**: Dense representations, like those learned by BERT, represent passages and queries as continuous vectors, enabling similarity comparisons for retrieval. [S11, S17, S19]
- **Dual Encoder vs Cross-Attention**: The choice between dual encoder and cross-attention architectures impacts the indexing process and the ability to summarize relevant aspects of retrieved documents. [S21, S48, S53]
- **REALM**: REALM pre-trains a retriever to learn a representation that aligns with the language model's embedding space, improving retrieval accuracy. [S44, S45, S47]
- **Long Context & RAG**: RAG can leverage longer contexts through retrieval, but challenges remain in effectively utilizing and reasoning with extended retrieved information. [S2, S61, S62]

**Students should already know:** Basic understanding of large language models (LLMs); Familiarity with the concept of retrieval in information systems; Knowledge of text embeddings and vector representations

## Learning objectives
1. Explain how RAG improves language model generation.
2. Compare and contrast sparse retrieval and dense representation methods.
3. Choose the appropriate retrieval architecture (dual encoder vs. cross-attention) for a given task.
4. Describe the concept of REALM and its impact on retrieval accuracy.

## Timed plan

### 0–5 min · Opening
Let's consider this: You're researching a complex topic for an essay. You could spend hours reading, but often you find yourself rereading the same sections. Retrieval Augmented Generation offers a way to intelligently access and incorporate relevant information, much like a well-organized research assistant.

### 5–18 min · Sparse Retrieval - TF-IDF and BM25 [S13, S15, S36, S57]
This section will introduce sparse retrieval methods, focusing on TF-IDF and BM25. TF-IDF measures term frequency within a document and inverse document frequency, giving more weight to rare terms. BM25 is a ‘fancy’ version of this, considering the number of documents containing a query term. These methods are based on the assumption that a document is relevant if it contains the terms we're searching for.

**Example:** Let's say we're searching for documents about ‘artificial intelligence’. TF-IDF would count how many times ‘artificial intelligence’ appears in a document. If it appears 5 times in a document of 1000 words, the TF score would be 5/1000 = 0.005. IDF would then calculate how rare ‘artificial intelligence’ is across all documents. Let’s assume IDF gives it a score of 3 (a rare term). The TF-IDF score would be 0.005 * 3 = 0.015. A document with a higher TF-IDF score would be considered more relevant.

**Ask:** Can you explain, in your own words, what the purpose of inverse document frequency (IDF) is within the TF-IDF calculation?

### 18–30 min · Dense Representations and Dual Encoders [S17, S19, S21, S48]
This section introduces dense representations for text, moving beyond simple bag-of-words models. We’ll start by explaining how averaging word embeddings, like those produced by BERT, can represent a passage or query. Specifically, we’ll look at using the [CLS] token representation from BERT, which provides a single vector summarizing the entire input. This approach aims to create embeddings where relevant queries and passages are similar.

**Example:** Consider the query 'climate change' and the passage 'The increasing global temperatures are causing significant changes in weather patterns.' Using BERT, the [CLS] token representation of 'climate change' and the [CLS] token representation of the passage would be averaged. The resulting vectors would be compared to determine similarity. A higher cosine similarity score indicates a greater degree of relatedness between the query and the passage.

**Ask:** Can you explain why averaging word embeddings, even with a sophisticated model like BERT, might not always perfectly capture the nuanced meaning of a text?

### 30–42 min · REALM and Long Context RAG [S19, S42, S61, S62]
This section introduces Retrieval Augmented Generation (RAG) using the REALM framework and explores the concept of long contexts within RAG. We begin by explaining how pretrained BERT models are used to generate embeddings, focusing on averaging the [CLS] token representation to align query and document embeddings. Then, we move to REALM, a pre-training approach that leverages retrieval augmentation by defining a probabilistic model with a single retrieved document as a key factor. Finally, we discuss the challenges of using long contexts in RAG, specifically the quadratic increase in inference cost and potential performance degradation with excessively long sequences.

**Example:** Let's consider a simplified REALM scenario. Suppose a user's query is 'What is the capital of France?' and the system retrieves the document: 'Paris is the capital of France and a major European city.' The model would create embeddings for 'What is the capital of France?' and 'Paris is the capital of France and a major European city.' REALM’s key idea is to treat the retrieved document as a latent factor, 'z', that connects the query 'x' and the target answer 'y'. The model learns to maximize the probability of the target answer given the query and the retrieved document, effectively aligning the representations.

**Ask:** Can you explain in your own words how the retrieval step in RAG contributes to the model's ability to generate more accurate answers?

### 42–55 min · Practice in pairs
Students solve the exercise below in pairs. Use the last minutes to compare answers.

### 55–60 min · Recap
Today we covered Retrieval Augmented Generation, a technique that blends language models with retrieval systems. We explored sparse retrieval (TF-IDF, BM25), dense representations (BERT), and architectures like dual encoders and cross-attention. REALM demonstrates a powerful approach to pre-training retrievers. Remember, RAG’s strength lies in grounding responses in retrieved information, but effectively handling long contexts remains a key challenge.

## Exercise
Professor Davies is researching the impact of different CPU architectures on gaming performance. He has collected data from several sources, including technical reviews, forum discussions, and academic papers. He wants to use RAG to answer student questions about CPU performance, but is experimenting with different retrieval methods. Here's the data he's provided:  
  
CPU Data:  
* Intel Core i7-13700K: Average FPS in Cyberpunk 2077: 120. Reviewers note excellent single-core performance and high clock speeds.  
1. Rank the following CPUs based on the information provided, from highest to lowest average FPS in Cyberpunk 2077.  
2. Explain why a sparse retrieval method might struggle to identify the connection between 'Intel Core i7-13700K' and 'thermal throttling'.  
3. Describe how averaging word embeddings could be used to represent a passage and why this approach is similar to a 'bag-of-words' model.

**Solution:**  
1. Intel Core i7-13700K (120 FPS)  
2. AMD (FPS not provided, assumed lower based on the context)  
2. Sparse retrieval relies on exact matching of terms. It does not understand semantic similarity. 'Thermal throttling' is not a direct term used to describe the i7-13700K, so a simple match wouldn't find the relevant information.  
3. Averaging word embeddings represents a passage by calculating the average of the numerical representations of its words. This is similar to a 'bag-of-words' model because it ignores word order and grammatical relationships.

## Useful links
- [AR-RAG: Autoregressive Retrieval Augmentation for Image Generation (arXiv)](https://arxiv.org/abs/2506.06962v3): This paper introduces AR-RAG, a method for improving image generation by using nearest neighbor retrieval, which is a core concept in retrieval-augmented generation.
- [Nearest neighbor search (Wikipedia)](https://en.wikipedia.org/wiki/Nearest_neighbor_search): Nearest neighbor search is a fundamental technique used in retrieval-augmented generation systems for finding relevant information.
- [REALM: Retrieval-Augmented Language Model Pre-Training (arXiv)](https://arxiv.org/abs/2002.08909v1): REALM describes retrieval-augmented language model pre-training, explaining the underlying mechanism of how retrieval is integrated into language models.
- [Large language model (Wikipedia)](https://en.wikipedia.org/wiki/Large_language_model): The definition of a large language model provides context for understanding the technology being discussed in the lecture.

## Where the claims come from
- ✓ “Inverse document frequency (IDF) measures how rare the term is.” (S13; found on the slide)
- ✓ “Using pretrained BERT representations Using [CLS] token representation Averaging representations of input tokens. This way we hope that relevant queries and passages will get “similar” embeddings.” (S19; found on the slide)
- ✓ “Key idea: defining a probabilistic model with a single retrieved document as the single latent factor.” (S42; found on the slide)
- ✓ AR-RAG: Autoregressive Retrieval Augmentation for Image Generation (arXiv): This paper introduces AR-RAG, a method for improving image generation by using nearest neighbor retrieval, which is a core concept in retrieval-augmented generation. (arxiv.org)
- ✓ Nearest neighbor search (Wikipedia): Nearest neighbor search is a fundamental technique used in retrieval-augmented generation systems for finding relevant information. (en.wikipedia.org)