// Ghost Catalog: SOM-DOC-11027 | somacomarchy.manager | SoMaCoSF
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons

// somacomarchy.manager panel: the Somacomarchy panel — one
// surface that manages the whole SoMaCoSF Omarchy plugin fleet
// (founder directive, 2026-12-02: "we need the somacomarchy
// panel, that manages all the plugins we make").
//
// The shell contract, mirrored from the estate's other panels: a
// panel entry point is an Item exposing open(payloadJson) and
// close(), and the Item must own its own FloatingWindow; a
// user-initiated window close is reported back through the
// injected `shell` facade so the host's open-state stays
// consistent.
//
// Where the fleet comes from: bin/manager-probe builds the rows
// at probe time from the fleet index (SoMaCoSF/somacomarchy-
// plugins, fleet.json — an index that carries no plugin code)
// fetched into this plugin's state dir by bin/manager-fetch,
// together with a clone of each plugin's OWN repo — never from
// a list baked into this file. Until a real index has been
// fetched, the probe falls back to the bundled seed and the
// header below says so, in plain words.
//
// Row state is computed from bytes: the cloned repo's manifest
// against the installed manifest. The index's version is a
// claim the clone verifies; a disagreement reads unknown, with
// the reason. An installed build ahead of its repo is never
// overwritten. Entries with no repo (Imbue Seat, Imbue Theme)
// are informational rows: their note shows, no install control.
//
// Install / Update (one tap per row): bin/manager-install
// clones the plugin's own repo, verifies its manifest id
// against the fleet id, and copies the clone root into
// ~/.config/omarchy/plugins/<id>/ — a replaced install is
// snapshotted to this plugin's state-dir backups first, never
// inside the plugins dir — then enables via omarchy-shell
// shell rescanPlugins and omarchy plugin enable <id> (the
// sequence omarchy plugin add itself runs after placing
// files; verified in the Omarchy source). Each attempt ends
// in one verdict line, shown on the row. A fleet entry's note
// (a branch route, a version split) rides on its row verbatim.
//
// Settings are panel controls (founder law): expanded —
// persisted by bin/manager-state, written by this panel. No
// file editing, ever.
Item {
  id: root

  property var settings: ({})

  // Host-injected by the panel Loader (shell.pluginShellFor
  // facade): summon/hide/toggle scoped to this plugin.
  property var shell: null
  property bool closingFromHost: false

  readonly property bool opened: window.visible
  property string notice: ""

  readonly property string pluginDir: {
    var url = String(Qt.resolvedUrl("."))
    return url.replace(/^file:\/\//, "")
  }
  readonly property string fetchPath: pluginDir + "bin/manager-fetch"
  readonly property string installPath: pluginDir + "bin/manager-install"
  readonly property string restartPath: pluginDir + "bin/manager-restart"
  readonly property string statePath: pluginDir + "bin/manager-state"

  property bool settingsLoaded: false
  property bool expanded: false

  // One fleet operation at a time: the id being installed or
  // updated ("" when idle), the id whose fetch is running, and
  // the last verdict per plugin id plus the panel-wide last
  // verdict (fetch results land there).
  property string busyId: ""
  property bool fetching: false
  property var verdicts: ({})
  property string lastVerdict: ""

  function open(payloadJson) {
    window.visible = true
    probe.refresh()
  }

  // Host-initiated close (`shell hide`): flip visibility without
  // notifying the host back; it already knows.
  function close() {
    closingFromHost = true
    window.visible = false
    closingFromHost = false
  }

  // User-initiated close (window chrome / Esc): tell the shell so
  // its open-state map stays consistent.
  function requestClose() {
    if (shell && typeof shell.hide === "function")
      shell.hide("somacomarchy.manager")
    else window.visible = false
  }

  function applySettings() {
    if (settingsLoaded || !probe.settings) return
    settingsLoaded = true
    expanded = probe.expanded
  }

  function saveSetting(key, value) {
    stateProcess.command = [statePath, "set", key, String(value)]
    stateProcess.running = true
  }

  function stateText(row) {
    if (!row) return ""
    if (row.state === "info")
      return "informational — no repo install for this entry"
    if (row.state === "not-installed")
      return "not installed · "
        + (row.repoVersion ? "repo " + row.repoVersion
           : "fleet claims " + (row.fleetVersion || "?")
             + " (Refresh verifies it against the repo)")
    if (row.state === "current")
      return "installed " + (row.installedVersion || "?") + " · current"
    if (row.state === "older")
      return "installed " + (row.installedVersion || "?")
        + " · repo " + (row.repoVersion || "?") + " — update available"
    if (row.state === "newer")
      return "installed " + (row.installedVersion || "?")
        + " · ahead of repo " + (row.repoVersion || "?")
        + " — the manager will not overwrite it"
    return "unknown — " + (row.reason || "state could not be read")
  }

  function refreshFleet() {
    if (fetching) return
    fetching = true
    root.lastVerdict = ""
    fetchProcess.running = true
  }

  function installRow(row) {
    if (busyId !== "" || !row || !row.action) return
    busyId = row.id
    installProcess.command = [installPath, row.id]
    installProcess.running = true
  }

  function restartShell() {
    restartProcess.running = true
  }

  Probe {
    id: probe
    intervalSec: 60
    onStatusChanged: root.applySettings()
  }

  Process {
    id: fetchProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.fetching = false
        var ok = false
        var detail = ""
        try {
          var parsed = JSON.parse(String(text || ""))
          ok = parsed && parsed.ok === true
          detail = ok ? ("fleet index fetched (" + (parsed.action || "")
            + (parsed.head ? ", " + parsed.head : "") + ")")
            : String((parsed && parsed.error) || "fetch failed")
        } catch (e) {
          detail = "fetch returned no readable result"
        }
        root.lastVerdict = detail
        probe.refresh()
      }
    }
  }

  Process {
    id: installProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var id = root.busyId
        var lines = String(text || "").split("\n")
        var verdict = ""
        for (var i = lines.length - 1; i >= 0; i--) {
          if (lines[i].indexOf("verdict:") === 0) {
            verdict = lines[i].substring("verdict:".length).trim()
            break
          }
        }
        if (verdict === "")
          verdict = "the install ended without a verdict — see the plugin state log"
        var next = {}
        for (var k in root.verdicts) next[k] = root.verdicts[k]
        next[id] = verdict
        root.verdicts = next
        root.lastVerdict = verdict
        root.busyId = ""
        probe.refresh()
      }
    }
  }

  Process {
    id: restartProcess
    running: false
    stdout: StdioCollector { waitForEnd: true }
  }

  Process {
    id: stateProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: probe.refresh()
    }
  }

  FloatingWindow {
    id: window
    title: "Somacomarchy"
    color: Color.popups.background
    implicitWidth: Math.min(root.expanded ? 900 : 660,
      Screen.width > 0 ? Screen.width - 40 : 660)
    implicitHeight: Math.min(root.expanded ? 940 : 720,
      Screen.height > 0 ? Screen.height - 60 : 720)
    visible: false

    onVisibleChanged: {
      if (!visible && !root.closingFromHost) root.requestClose()
    }

    Rectangle {
      anchors.fill: parent
      color: Color.popups.background
      radius: Style.cornerRadius
      focus: true
      Keys.onEscapePressed: root.requestClose()

      Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: Style.space(16)
        contentWidth: width
        contentHeight: panelCol.implicitHeight
        clip: true
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
          id: panelCol
          width: flick.width
          spacing: Style.space(10)

          RowLayout {
            Layout.fillWidth: true
            spacing: Style.space(8)

            // The Imbue hex mark: gold means live/active in
            // estate grammar — here, the fleet view comes from
            // the fetched fleet index.
            Canvas {
              id: hexMark
              width: 22
              height: 22
              property bool live: probe.source === "super"
              onLiveChanged: requestPaint()
              onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                var w = width, h = height, cx = w / 2, cy = h / 2
                var r = Math.min(w, h) / 2 - 1
                ctx.beginPath()
                for (var i = 0; i < 6; i++) {
                  var a = Math.PI / 3 * i - Math.PI / 2
                  var x = cx + r * Math.cos(a), y = cy + r * Math.sin(a)
                  if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y)
                }
                ctx.closePath()
                ctx.fillStyle = live ? "#C9A227"
                  : Qt.darker(Color.foreground, 1.8)
                ctx.fill()
              }
            }

            Text {
              text: "Somacomarchy"
              color: Color.foreground
              font.pixelSize: Style.font.title || Style.font.body
              font.bold: true
            }

            Text {
              Layout.fillWidth: true
              text: probe.status
                ? (probe.fleet.length + " plugins · fleet source: "
                   + probe.source)
                : "checking…"
              color: Qt.darker(Color.foreground, 1.5)
              font.pixelSize: Style.font.caption
            }

            Button {
              text: root.expanded ? "Shrink" : "Expand"
              onClicked: {
                root.expanded = !root.expanded
                root.saveSetting("expanded", root.expanded)
              }
            }

            Button {
              text: root.fetching ? "Fetching…" : "Refresh"
              enabled: !root.fetching
              onClicked: root.refreshFleet()
            }
          }

          // The fleet source, stated plainly whenever it is not
          // the real index: a seed is a stand-in, and the
          // panel says so instead of dressing it up.
          GroupBox {
            Layout.fillWidth: true
            title: "Fleet source"
            visible: probe.status && probe.source !== "super"

            Text {
              anchors.fill: parent
              text: probe.source === "seed"
                ? "This list comes from the bundled seed, not the fleet index yet. "
                  + "Refresh fetches SoMaCoSF/somacomarchy-plugins (the index: "
                  + "fleet.json, no plugin code) and clones each plugin's own repo. "
                  + "Install runs from the fetched index, so Install stays off "
                  + "until then."
                : "No fleet manifest could be read. Refresh fetches the fleet index "
                  + "(SoMaCoSF/somacomarchy-plugins); if it carries no fleet.json yet, "
                  + "there is honestly nothing to list."
              color: Color.foreground
              font.pixelSize: Style.font.body
              wrapMode: Text.Wrap
            }
          }

          GroupBox {
            Layout.fillWidth: true
            title: "Plugins"

            ColumnLayout {
              anchors.fill: parent
              spacing: Style.space(8)

              ListView {
                id: fleetView
                Layout.fillWidth: true
                Layout.preferredHeight: root.expanded ? 520 : 380
                clip: true
                spacing: Style.space(10)
                model: probe.fleet

                delegate: ColumnLayout {
                  width: ListView.view.width
                  spacing: Style.space(2)

                  RowLayout {
                    Layout.fillWidth: true
                    spacing: Style.space(8)

                    Text {
                      text: String(modelData.name || modelData.id || "")
                      color: Color.foreground
                      font.pixelSize: Style.font.body
                      font.bold: true
                    }

                    Text {
                      Layout.fillWidth: true
                      text: String(modelData.id || "")
                        + (modelData.fleetStatus
                           ? "  ·  " + String(modelData.fleetStatus) : "")
                        + (modelData.enabled === true ? "  ·  enabled" : "")
                      color: Qt.darker(Color.foreground, 1.5)
                      font.pixelSize: Style.font.caption
                    }

                    Button {
                      text: root.busyId === modelData.id
                        ? "Working…"
                        : modelData.action === "install" ? "Install"
                        : modelData.action === "update" ? "Update"
                        : "—"
                      visible: !!modelData.action || root.busyId === modelData.id
                      enabled: !!modelData.action && root.busyId === ""
                        && probe.source === "super"
                      onClicked: root.installRow(modelData)
                    }
                  }

                  Text {
                    Layout.fillWidth: true
                    text: root.stateText(modelData)
                    color: modelData.state === "older" ? "#C9A227"
                      : Color.foreground
                    font.pixelSize: Style.font.body
                    wrapMode: Text.Wrap
                  }

                  Text {
                    Layout.fillWidth: true
                    visible: !!modelData.note
                    text: String(modelData.note || "")
                    color: Qt.darker(Color.foreground, 1.4)
                    font.pixelSize: Style.font.caption
                    wrapMode: Text.Wrap
                  }

                  Text {
                    Layout.fillWidth: true
                    visible: !!(root.verdicts[modelData.id])
                    text: String(root.verdicts[modelData.id] || "")
                    color: String(root.verdicts[modelData.id] || "")
                      .indexOf("failed") === 0 ? "#c0392b" : Color.accent
                    font.pixelSize: Style.font.caption
                    wrapMode: Text.Wrap
                  }
                }

                Text {
                  anchors.centerIn: parent
                  visible: fleetView.count === 0
                  text: "No fleet entries — Refresh to fetch the fleet index."
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.body
                }
              }
            }
          }

          RowLayout {
            Layout.fillWidth: true
            spacing: Style.space(8)

            Text {
              Layout.fillWidth: true
              text: root.lastVerdict
              color: Qt.darker(Color.foreground, 1.3)
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            Button {
              text: "Restart shell"
              onClicked: root.restartShell()
            }
          }

          Text {
            Layout.fillWidth: true
            text: "Installs clone the plugin's own repo into ~/.config/omarchy/plugins and enable it. "
              + "A replaced install is snapshotted to this panel's backups first. "
              + "An installed build ahead of its repo is never overwritten. "
              + "After an install or update, Restart shell loads the new panels."
            color: Qt.darker(Color.foreground, 1.5)
            font.pixelSize: Style.font.caption
            wrapMode: Text.Wrap
          }
        }
      }
    }
  }
}
