# Bale2Drive

Android client for encrypted file storage in a private Bale channel.

## Build
GitHub Actions builds a debug APK. The workflow copies the generated file to `releases/bale2drive-debug.apk` in this repository and also uploads it as an Actions artifact.

## Requirements
- Android 7.0 (API 24) or newer
- A Bale bot token
- A private Bale channel where the bot can post and pin messages
- An encryption password

Application source is under `app/`. Never commit bot tokens, passwords, or personal configuration files.
