"""Entry point for the Pipecat runner.

    uv run bot.py        # then open http://localhost:7860/ (the call page; /client/ is Pipecat's dev client)

The runner looks for a `bot(runner_args)` function in this file. All the logic lives in the
`voiceagent` package under src/; this file only exposes that function and starts the runner.
"""

from voiceagent.session import bot

__all__ = ["bot"]

if __name__ == "__main__":
    from pipecat.runner.run import app, main

    from voiceagent.access import install
    from voiceagent.webpage import install as install_call_page

    # the access code and daily cap; only active when ACCESS_CODE is set (see voiceagent/access.py)
    install(app)
    # the patient call page at /call/, which also becomes the front page (see voiceagent/webpage.py)
    install_call_page(app)
    main()
