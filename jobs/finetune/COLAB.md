# Fine-tune Vett's rubric scorer on Google Colab

You'll review the held-out labels, run the supplied notebook on a GPU, and bring the LoRA adapter back to Vett. Use a Google account for Colab and a Hugging Face account for the base model. A free Colab runtime can provide a GPU subject to availability. [Colab FAQ](https://research.google.com/colaboratory/faq.html)

## 1. Review the test labels locally

1. Open `eval/scorer/review.csv` in Excel or another CSV editor. If Excel shows one column, use **Data → From Text/CSV** and select **Comma** as the delimiter.
2. Read the idea, student profile, evidence, and scoring anchors. A `Practice finding` is a hypothetical fact for that exercise and is labeled separately from the public source quote. The practice findings give you enough detail to check a numeric score against an anchor. If the evidence cannot distinguish the anchors, use `ABSTAIN` with confidence `0`. Use numeric `0` when the evidence supports the lowest anchor. Edit the reason and space-separated evidence IDs as needed, then mark `reviewed` as `YES` for at least 60 rows. Use only IDs shown in that row.
3. Save as **CSV UTF-8**, keeping the original column names, then run this from the Vett folder in PowerShell.

   ```powershell
   uv run --locked python -m jobs.finetune.review_labels collect
   ```

The command validates your changes and writes `eval/scorer/reviewed_test.jsonl`. Keep that file local for evaluation. Colab only needs the refreshed 312-row `v2` training split. The practice findings are kept out of the knowledge base. Training and review use separate idea IDs and different practice findings.

## 2. Get model access and open the notebook

1. Sign in to Hugging Face and request access to **Llama 3.2 3B Instruct**. Wait for access before starting the GPU runtime. [Model and license](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct)
2. Create a Hugging Face token with read access to the model. [Hugging Face token settings](https://huggingface.co/settings/tokens)
3. In Colab, choose **File → Upload notebook** and select `jobs/finetune/train_colab_qlora.ipynb`. [Google Colab](https://colab.research.google.com/)
4. Choose **Runtime → Change runtime type → T4 GPU**, then save. If Colab has no free GPU available, leave the run for another time.
5. Open **Secrets** in the left sidebar, create `HF_TOKEN`, paste the token as its value, and allow notebook access. The notebook loads the token from Secrets. It does not need your GitHub or Groq credentials.

## 3. Upload, train, and download

1. Run the notebook cells in order from the top.
2. The setup cells check for a GPU, enough runtime disk, and access to the gated model. When the upload cell opens, select **both** `jobs/finetune/train_qlora.py` and `eval/scorer/train.jsonl`. Wait for **Preflight passed** before starting training.
3. Run the training cell through completion. It shows model-loading progress, periodic loss updates about every 12.5% of training, and a final metrics summary. Setup and runtime vary with GPU availability and download speed. If a cell fails, keep the error output and tell me which cell failed.
4. Run the final cell to download `vett_adapter.zip`. Save it as `artifacts/vett_adapter.zip` under the Vett root.

## 4. What to hand back

Tell me when `eval/scorer/reviewed_test.jsonl` and `artifacts/vett_adapter.zip` are ready. I’ll import the adapter into Windows Ollama, verify that it loads against the Llama 3.2 3B base, and run the same held-out rows through the base, fine-tuned, and hosted scorers. For the hosted comparison, Vett uses your existing Groq project with `GROQ_MODEL=openai/gpt-oss-20b`.

Ollama 0.40.15 rejects stand-alone LoRA adapters. For local serving, Vett converts the Colab adapter to F16 GGUF with llama.cpp, merges it into a new copy of the existing `llama3.2:3b` model, and quantizes the result to Q4_K_M. The original Colab adapter remains in the ZIP. The deployable model and its Modelfile live under `artifacts/vett_adapter/`. [llama.cpp export tool](https://github.com/ggml-org/llama.cpp/blob/master/tools/export-lora/README.md)

1. In Colab, close the Secrets panel and expand the completed training cell. Capture the GPU name, training row count, runtime, and final loss together. Save it as `docs/screenshots/finetune-training.png`.
2. After the local evaluation finishes, capture the full Base vs. Fine-Tuned vs. Hosted metrics table. Save it as `docs/screenshots/finetune-comparison.png`.
