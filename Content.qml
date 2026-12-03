// Ghost Catalog: SOM-DOC-11056 | somacomarchy.manager | SoMaCoSF
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import qs.Commons

// somacomarchy.manager as CONTAINER CONTENT (SOM-DOC-11054
// §3, SOM-DOC-11056): the component the panel container loads
// when a manager instance is displayed. It owns no window
// and no header — the container's chrome carries those — and
// it renders this surface's standing from its own probe: the
// fleet's rows, each graded from bytes (the cloned repo's
// manifest against the installed manifest), and the source
// the view came from.
//
// The contained act is the panel's own refresh verb —
// bin/manager-fetch, bound to Ctrl+R per the SOM-DOC-11058
// map the registration declares in full. Installs are NOT
// carried here: an install is a per-row tap in the
// standalone panel (the map's Return), and the map
// deliberately invents no apply-all verb (KB8 honesty) —
// none is offered here either.
//
// No chat fields: the manager is not a chat host. Its fleet
// view becomes Mission Control's data source (CT34); this
// seat is that view's standing.
//
// The container hands the instance context in through the
// `containerContext` property ({surface, panelId, instanceId,
// sessionUuid, pluginRoot, capabilities}) after loading.
//
// Every text element is a read-only TextEdit with
// selectByMouse (CT7). QML rendering is UNVERIFIED until the
// box, the fleet's standing grade.
Item {
  id: root

  property var containerContext: null

  readonly property string pluginDir: {
    var url = String(Qt.resolvedUrl("."))
    return url.replace(/^file:\/\//, "")
  }
  readonly property string fetchPath: pluginDir + "bin/manager-fetch"

  property bool fetchBusy: false
  property string fetchNotice: ""

  Probe {
    id: probe
    intervalSec: 60
  }

  Shortcut {
    sequence: "Ctrl+R"
    onActivated: root.fetchFleet()
  }

  function fetchFleet() {
    if (fetchBusy) return
    fetchBusy = true
    fetchNotice = "fetching the fleet index…"
    fetchProcess.running = true
  }

  Process {
    id: fetchProcess
    running: false
    command: [root.fetchPath]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) {
        root.fetchBusy = false
        root.fetchNotice = "fetch returned — the rows above "
          + "re-read from the probe."
        probe.refresh()
      }
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) {
        var line = String(text || "").trim().split("\n")[0]
        if (line)
          root.fetchNotice = line
      }
    }
  }

  Flickable {
    anchors.fill: parent
    contentWidth: width
    contentHeight: col.implicitHeight
    clip: true
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    ColumnLayout {
      id: col
      width: parent.width
      spacing: Style.space(8)

      TextEdit {
        Layout.fillWidth: true
        text: "Manager — the fleet's view of itself: every "
          + "plugin's state computed from bytes, never from "
          + "claims. The fleet list comes from the fetched "
          + "index; each plugin installs from its own repo."
        readOnly: true
        selectByMouse: true
        color: Color.foreground
        font.pixelSize: Style.font.body
        wrapMode: TextEdit.Wrap
      }

      TextEdit {
        Layout.fillWidth: true
        visible: root.containerContext !== null
        text: root.containerContext
          ? "instance " + String(root.containerContext.instanceId)
            + " · session "
            + String(root.containerContext.sessionUuid)
            + " · panel " + String(root.containerContext.panelId)
          : ""
        readOnly: true
        selectByMouse: true
        color: Color.accent
        font.pixelSize: Style.font.caption
        wrapMode: TextEdit.Wrap
      }

      TextEdit {
        Layout.fillWidth: true
        text: "Fleet source — "
          + (probe.repoFetched
             ? "fetched from the index repo"
             : String(probe.source || "unread"))
          + (probe.sourceDetail
             ? " · " + String(probe.sourceDetail) : "")
          + " · " + String(probe.fleet.length) + " rows"
        readOnly: true
        selectByMouse: true
        color: Color.foreground
        font.pixelSize: Style.font.caption
        wrapMode: TextEdit.Wrap
      }

      RowLayout {
        spacing: Style.space(8)
        Button {
          text: root.fetchBusy ? "Fetching…" : "Fetch fleet"
          enabled: !root.fetchBusy
          onClicked: root.fetchFleet()
        }
        TextEdit {
          Layout.fillWidth: true
          text: root.fetchNotice
          visible: root.fetchNotice !== ""
          readOnly: true
          selectByMouse: true
          color: Color.accent
          font.pixelSize: Style.font.caption
          wrapMode: TextEdit.Wrap
        }
      }

      Repeater {
        model: probe.fleet
        delegate: TextEdit {
          Layout.fillWidth: true
          text: String(modelData.name || modelData.id || "")
            + " — " + String(modelData.state || "unknown")
            + (modelData.installedVersion
               ? " · installed "
                 + String(modelData.installedVersion) : "")
            + (modelData.fleetVersion
               ? " · index "
                 + String(modelData.fleetVersion) : "")
            + (modelData.reason
               ? " · " + String(modelData.reason) : "")
          readOnly: true
          selectByMouse: true
          color: Color.foreground
          font.pixelSize: Style.font.caption
          wrapMode: TextEdit.Wrap
        }
      }

      TextEdit {
        Layout.fillWidth: true
        visible: probe.error !== ""
        text: probe.error
        readOnly: true
        selectByMouse: true
        color: Color.accent
        font.pixelSize: Style.font.caption
        wrapMode: TextEdit.Wrap
      }

      TextEdit {
        Layout.fillWidth: true
        text: "Installs and updates are per-row taps in "
          + "the standalone panel — this seat never offers "
          + "an apply-all, because the panel has none. The "
          + "fetched index itself is this surface's "
          + "declared artifact — the container's door "
          + "below lists and opens it."
        readOnly: true
        selectByMouse: true
        color: Color.foreground
        font.pixelSize: Style.font.caption
        wrapMode: TextEdit.Wrap
      }
    }
  }
}
