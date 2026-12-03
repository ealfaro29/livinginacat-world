"""Built-in Entity runtime hooks.

Every module in this package is auto-imported by `Runtime.start()` via
`entity.agent.runtime.hook.load_hooks()`. To add a new hook, create a new
`.py` file here that uses `@register` from `entity.agent.runtime.hook` —
no other wiring required.
"""
