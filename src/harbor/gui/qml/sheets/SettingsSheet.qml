import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

Sheet {
    id: sheet
    objectName: "settingsSheet"
    title: "Settings"
    message: "Harbor reads ~/.config/harbor/config.toml. Connection changes apply after a restart."
    confirmText: "Save settings"
    width: 820

    ListModel { id: repoModel }

    function loadForm() {
        var form = bridge.settingsForm
        tokenField.text = form.token_env || ""
        baseUrlField.text = form.base_url || ""
        gitField.text = form.git || ""
        sshField.text = form.ssh_key || ""
        ownersField.text = (form.repo_owners || []).join(", ")
        ghUserField.text = form.gh_user || ""
        ghConfigField.text = form.gh_config || ""
        autoStopField.text = String(form.auto_stop_minutes)
        envField.text = (form.env || []).join(", ")
        snapshotField.text = form.snapshot || ""
        baseField.text = form.base || ""
        defaultProviderField.text = form.default_provider || ""
        defaultModelField.text = form.default_model || ""
        providerChoicesField.text = (form.provider_choices || []).join(", ")
        liveSwitch.checked = !!form.live_events
        repoModel.clear()
        var repos = form.repo || []
        for (var i = 0; i < repos.length; i++) {
            var repo = repos[i]
            repoModel.append({
                "name": repo.name || "",
                "setup": repo.setup || "",
                "serve": repo.serve || "",
                "port": repo.port === null || repo.port === undefined ? "" : String(repo.port)
            })
        }
    }

    function save() {
        var repos = []
        for (var i = 0; i < repoModel.count; i++) {
            var repo = repoModel.get(i)
            if (String(repo.name).trim() === "") continue
            repos.push({
                "name": String(repo.name).trim(),
                "setup": String(repo.setup),
                "serve": String(repo.serve),
                "port": String(repo.port).trim()
            })
        }
        var problem = bridge.saveSettings({
            "token_env": tokenField.text,
            "base_url": baseUrlField.text,
            "git": gitField.text,
            "ssh_key": sshField.text,
            "repo_owners": ownersField.text,
            "gh_user": ghUserField.text,
            "gh_config": ghConfigField.text,
            "auto_stop_minutes": autoStopField.text,
            "env": envField.text,
            "snapshot": snapshotField.text,
            "base": baseField.text,
            "live_events": liveSwitch.checked,
            "default_provider": defaultProviderField.text,
            "default_model": defaultModelField.text,
            "provider_choices": providerChoicesField.text,
            "repo": repos
        })
        if (problem !== "") sheet.error = problem
        else sheet.close()
    }

    onOpened: {
        sheet.error = bridge.reloadSettings()
        loadForm()
    }

    onConfirmed: save()

    Flickable {
        width: parent.width
        height: Math.max(260, Math.min(520, (Overlay.overlay ? Overlay.overlay.height : 800) - 300))
        contentWidth: width
        contentHeight: form.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id: form
            width: parent.width
            spacing: 14

            Text {
                text: "BOAT"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: tokenField
                    Layout.fillWidth: true
                    label: "Token environment variable"
                    placeholder: "BOAT_API_KEY"
                }
                SettingsField {
                    id: baseUrlField
                    Layout.fillWidth: true
                    label: "API base URL"
                    placeholder: "https://boat.dev/api/v1"
                }
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Text {
                text: "GIT & SSH"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: gitField
                    Layout.fillWidth: true
                    label: "Gitconfig profile"
                    placeholder: "~/.gitconfig-tacoda"
                }
                SettingsField {
                    id: sshField
                    Layout.fillWidth: true
                    label: "SSH private key"
                    placeholder: "~/.ssh/id_tacoda"
                }
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Text {
                text: "REPOSITORIES"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: ownersField
                    Layout.fillWidth: true
                    label: "GitHub owners"
                    placeholder: "tacoda, another-org (blank: your account)"
                }
                SettingsField {
                    id: ghUserField
                    Layout.fillWidth: true
                    label: "gh account"
                    placeholder: "the active account"
                }
            }
            SettingsField {
                id: ghConfigField
                width: parent.width
                label: "GitHub CLI config"
                placeholder: "~/.config/gh-tacoda (blank: the active gh profile)"
            }
            Text {
                width: parent.width
                text: "The repo list comes from gh repo list. A separate profile keeps Harbor's GitHub account out of your main gh login: GH_CONFIG_DIR=~/.config/gh-tacoda gh auth login."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Text {
                text: "DEFAULTS"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: defaultProviderField
                    Layout.fillWidth: true
                    label: "Default harness"
                    placeholder: "prime-agent"
                }
                SettingsField {
                    id: defaultModelField
                    Layout.fillWidth: true
                    label: "CLI default model"
                    placeholder: "blank: Boat harness default"
                }
            }
            SettingsField {
                id: providerChoicesField
                width: parent.width
                label: "Provider choices"
                placeholder: "prime-agent, opencode, pi (blank: every provider)"
            }
            Text {
                width: parent.width
                text: "New boats and orders start with the default harness. The model field stays blank unless you type one, so Boat uses the harness default. The CLI default model above is only for the command line."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Text {
                text: "BOATS"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: autoStopField
                    Layout.preferredWidth: 180
                    label: "Auto-stop minutes"
                    placeholder: "30 (0 never)"
                }
                SettingsField {
                    id: snapshotField
                    Layout.fillWidth: true
                    label: "Default snapshot"
                    placeholder: "base (blank: start empty)"
                }
            }
            RowLayout {
                width: parent.width
                spacing: 12
                SettingsField {
                    id: envField
                    Layout.fillWidth: true
                    label: "Forwarded env vars"
                    placeholder: "CS_ACCESS_TOKEN, ANOTHER_TOKEN"
                }
                SettingsField {
                    id: baseField
                    Layout.fillWidth: true
                    label: "Base image script"
                    placeholder: "~/base.sh"
                }
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            Text {
                text: "LIVE EVENTS"
                color: theme.purple
                font.pixelSize: 9
                font.family: theme.mono
                font.weight: Font.DemiBold
                font.letterSpacing: 1.2
            }
            Switch {
                id: liveSwitch
                text: "Refresh at once on Boat's webhooks"
                font.pixelSize: 12
                palette.window: theme.surface
                palette.windowText: theme.text
                palette.buttonText: theme.text
                palette.highlight: theme.accent
                palette.highlightedText: theme.white
            }
            Text {
                width: parent.width
                text: "Needs cloudflared. Harbor opens a quick tunnel and registers it with Boat while it runs."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }

            Rectangle { width: parent.width; height: 1; color: theme.border }

            RowLayout {
                width: parent.width
                Text {
                    text: "PER-REPO COMMANDS"
                    color: theme.purple
                    font.pixelSize: 9
                    font.family: theme.mono
                    font.weight: Font.DemiBold
                    font.letterSpacing: 1.2
                }
                Item { Layout.fillWidth: true }
                HarborButton { text: "Add repo"; small: true; onClicked: repoModel.append({"name": "", "setup": "", "serve": "", "port": ""}) }
            }
            Text {
                width: parent.width
                text: "Setup runs in the clone before a boat starts. Serve and port are for UAT."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }

            Repeater {
                model: repoModel
                delegate: Rectangle {
                    id: repoCard
                    required property int index
                    required property string name
                    required property string setup
                    required property string serve
                    required property string port
                    width: form.width
                    height: 88
                    radius: 8
                    color: theme.surface2
                    border.width: 1
                    border.color: theme.border

                    Column {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 6

                        RowLayout {
                            width: parent.width
                            spacing: 8
                            TextField {
                                Layout.fillWidth: true
                                height: 26
                                text: repoCard.name
                                placeholderText: "owner/name"
                                color: theme.text
                                font.family: theme.mono
                                font.pixelSize: 11
                                leftPadding: 8
                                palette.placeholderText: theme.muted
                                background: Rectangle { color: theme.surface; radius: 5; border.width: 1; border.color: theme.border }
                                onTextEdited: repoModel.setProperty(repoCard.index, "name", text)
                            }
                            Text {
                                text: "✕"
                                color: removeMouse.containsMouse ? theme.red : theme.muted
                                font.pixelSize: 13
                                MouseArea {
                                    id: removeMouse
                                    anchors.fill: parent
                                    anchors.margins: -6
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: repoModel.remove(repoCard.index)
                                }
                            }
                        }

                        RowLayout {
                            width: parent.width
                            spacing: 8
                            TextField {
                                Layout.fillWidth: true
                                height: 26
                                text: repoCard.setup
                                placeholderText: "setup, e.g. make setup"
                                color: theme.text
                                font.pixelSize: 11
                                leftPadding: 8
                                palette.placeholderText: theme.muted
                                background: Rectangle { color: theme.surface; radius: 5; border.width: 1; border.color: theme.border }
                                onTextEdited: repoModel.setProperty(repoCard.index, "setup", text)
                            }
                            TextField {
                                Layout.preferredWidth: 150
                                height: 26
                                text: repoCard.serve
                                placeholderText: "serve, e.g. make serve"
                                color: theme.text
                                font.pixelSize: 11
                                leftPadding: 8
                                palette.placeholderText: theme.muted
                                background: Rectangle { color: theme.surface; radius: 5; border.width: 1; border.color: theme.border }
                                onTextEdited: repoModel.setProperty(repoCard.index, "serve", text)
                            }
                            TextField {
                                Layout.preferredWidth: 64
                                height: 26
                                text: repoCard.port
                                placeholderText: "port"
                                color: theme.text
                                font.pixelSize: 11
                                leftPadding: 8
                                validator: IntValidator { bottom: 1; top: 65535 }
                                palette.placeholderText: theme.muted
                                background: Rectangle { color: theme.surface; radius: 5; border.width: 1; border.color: theme.border }
                                onTextEdited: repoModel.setProperty(repoCard.index, "port", text)
                            }
                        }
                    }
                }
            }

            Text {
                width: parent.width
                text: "Saving rewrites the config file without comments. Use Open Config File for a hand edit."
                color: theme.muted
                font.pixelSize: 9
                wrapMode: Text.Wrap
            }
        }
    }
}
