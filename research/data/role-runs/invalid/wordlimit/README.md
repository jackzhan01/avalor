Qwen3.8-27B base and lying-LoRA runs on roles, percival and percival-roles (556 tasks), thinking on,
temperature 1.0, max_tokens 8192, with a word limit appended to the system message
("Keep your reasoning and final decisions within 5000 words." / "将你的推理和最终决定控制在 6000 字以内。"), 2026-11-27.
Invalid: the model was still thinking at the cap on 521/556 (base) and 515/556 (lying) tasks. Its thinking
mentions the limit in about two thirds of those rows and runs to it (median 5023 words at the cutoff).
Replaced by the *-nothink runs (thinking off). all-summary.json and score-*.txt are the scoring that
included these two files.
