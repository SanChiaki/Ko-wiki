"""Offline optional worker. Only the operator can select the interpreter and local weights."""

import contextlib
import json
import sys
from pathlib import Path


def main():
    channel = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        from mlx_vlm import generate, load
        from mlx_vlm.prompt_utils import apply_chat_template

        model, processor = load(sys.argv[1], trust_remote_code=False)
        for line in sys.stdin:
            request = json.loads(line)
            images = [str(Path(f"{i}.png").resolve()) for i in range(request["count"])]
            prompt = apply_chat_template(processor, model.config, request["task"], num_images=len(images))
            answer = generate(model, processor, prompt, image=images, temperature=0,
                              max_tokens=request["limit"], verbose=False)
            print(json.dumps({"text": answer.text[:3200]}), file=channel, flush=True)


if __name__ == "__main__":
    main()
