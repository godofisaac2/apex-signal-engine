# MetaApi Token Rotation

If a MetaApi token was exposed in chat, logs, terminal output, screenshots, or
docs, revoke it in MetaApi and generate a new token.

Store the replacement token only in the local Apex platform `.env`. Do not paste
tokens into chat or shell commands. Restart the Apex backend and signal engine
after rotating credentials.
