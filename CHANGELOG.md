# Changelog

## v1.0.1 (pending release)

- Use isolated system Python for privileged installer, CLI, configurator and systemd entry points. Document the trusted installation source and pin the public installation instructions to this release.
- Back up the old installation and restore affected files and systemd state on installation errors. Stop and verify the daemon during uninstall even if the unit file is missing.
- Record uncertainty before persistent ACPI changes. Recover program state by reapplying the saved color and brightness with the existing `on` command.
- Validate the rainbow interval and EV_KEY names. Serialize interactive setup sessions.
- Pin both GitHub Actions to verified upstream commit SHAs and add offline regression tests for the seven audit findings.

Physical verification of v1.0.1 is pending. The owner verified all v1.0.0 functions, including five rainbow speeds, on THUNDEROBOT 911S, board V150RNJS-HL, BIOS 1.07.07TQLM1.

## v1.0.0

- Initial release with keyboard RGB control, configurable hotkeys and five rainbow speed presets.
