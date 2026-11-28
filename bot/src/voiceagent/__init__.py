"""Voice receptionist for small clinics: a Pipecat voice bot whose tools are n8n workflows.

Modules, from the outside in:

    session     the call: builds the pipeline, handles connect and disconnect
    providers   speech-to-text, text-to-speech and the LLM, chosen from settings
    tools       the n8n MCP tools and the spoken filler while a tool runs
    observers   latency measurement and the spoken apology when something fails
    guardrails  the deterministic emergency check that runs before the LLM
    calllog     what is recorded about each call, and how it is posted to n8n
    prompts     everything the assistant says or is told to say
    config      settings: where they come from and how they are validated
"""
