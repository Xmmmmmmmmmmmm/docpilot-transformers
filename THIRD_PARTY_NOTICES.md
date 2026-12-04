# Sources and third-party components

Original DocPilot application code is covered by the root MIT LICENSE. This
does not relicense upstream documentation, source excerpts, model weights or
installed dependencies.

- Transformers documentation and source excerpts: Hugging Face team,
  https://github.com/huggingface/transformers, commit
  `8cb5963cc22174954e7dca2c0a3320b7dc2f4edc` (v4.57.1), Apache-2.0.
  The original license is retained in `licenses/TRANSFORMERS-LICENSE`.
  Corpus paths, hashes and selected source ranges are in
  `evaluation/corpus_recipe.json`. Recorded answers contain excerpts from
  these files; they remain covered by the upstream license. Excerpts are
  selected and stripped of presentation markup, with original line positions
  preserved. No downloaded Python source is executed.
- Multilingual E5-small: https://huggingface.co/intfloat/multilingual-e5-small,
  revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`. The pinned model card
  declares MIT. Model weights/tokenizer are downloaded separately and are
  not included in the source/release archive. Their manifest records source
  URLs and checksums. DocPilot did not train this model.
- NumPy 2.3.5: BSD license and bundled component notices; see the installed
  distribution's license files. ONNX Runtime 1.23.2: MIT. Hugging Face
  Tokenizers 0.22.1: Apache-2.0. These packages are installed through pip and
  are not vendored into the release archive; retain their own licenses when
  redistributing a combined environment.

- Optional recovery workflow: LangGraph 1.2.24, langgraph-checkpoint 4.3.2,
  and langgraph-checkpoint-sqlite 3.1.3 declare MIT in their installed
  distribution metadata. Sources:
  https://github.com/langchain-ai/langgraph/tree/main/libs/langgraph and
  https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint-sqlite.
  These packages provide graph execution and checkpoint persistence; DocPilot
  supplies the bounded nodes, source identity checks and request journal.
  Dependencies are installed separately, not vendored in the source archive.

Framework ideas and reading references are listed in the README. DocPilot
does not claim authorship of the official documentation, pretrained model,
third-party inference libraries or reference projects. No enterprise users,
production scale or business gains are claimed.
