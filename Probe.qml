import QtQuick
import Quickshell.Io

// Shared state probe for somacomarchy.manager.
//
// Runs bin/manager-probe on an interval and parses its single
// JSON status object: the fleet rows (built at probe time from
// the fleet index — or the bundled seed, and the object says
// which), each row's state computed from the cloned repo's
// manifest against the installed manifest, and this panel's
// own settings. The QML never invents state — a field the
// probe could not read stays null and the surface says so.
//
// Path seam (UNVERIFIED in the real shell, same note as the
// fleet's other probes): the script path is derived from this
// file's own URL via Qt.resolvedUrl, standard Quickshell
// behavior.
Item {
  id: root
  visible: false

  property int intervalSec: 60

  // Parsed probe output; null until the first probe lands.
  property var status: null
  property string error: ""

  readonly property string pluginDir: {
    var url = String(Qt.resolvedUrl("."))
    return url.replace(/^file:\/\//, "")
  }
  readonly property string probePath: pluginDir + "bin/manager-probe"

  Process {
    id: probeProcess
    running: false
    command: [root.probePath]

    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.apply(text)
    }
  }

  Timer {
    interval: Math.max(15, root.intervalSec) * 1000
    running: true
    repeat: true
    onTriggered: root.refresh()
  }

  Component.onCompleted: refresh()

  function refresh() {
    if (!probeProcess.running) probeProcess.running = true
  }

  function apply(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (!parsed || typeof parsed !== "object") {
      root.error = "probe returned no readable status"
      root.status = null
      return
    }
    root.status = parsed
    root.error = parsed.error || ""
  }

  // Convenience views over the raw status.
  // "super" | "seed" | "none" — the panel prints it verbatim.
  readonly property string source: status && status.source
    ? String(status.source) : "none"
  readonly property string sourceDetail: status && status.sourceDetail
    ? String(status.sourceDetail) : ""
  readonly property bool repoFetched: !!(status && status.repoFetched)

  readonly property var fleet: status && Array.isArray(status.fleet)
    ? status.fleet : []

  // This panel's settings, as persisted by bin/manager-state
  // (defaults merged there). Null until the first probe lands;
  // the panel falls back to the documented defaults meanwhile.
  readonly property var settings: status && status.settings
    ? status.settings : null
  readonly property bool expanded: !!(settings && settings.expanded)
  readonly property int refreshIntervalSec: settings
    && settings.refreshIntervalSec
    ? Number(settings.refreshIntervalSec) : 60
}
