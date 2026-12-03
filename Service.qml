import QtQuick

// somacomarchy.manager service: the headless owner of the fleet
// probe.
//
// Mounted at startup (manifest keepLoaded: true). It keeps the
// probe warm so the panel opens on fresh fleet state. It owns no
// plugin lifecycle: installing and enabling happen only from the
// panel, on the operator's tap — the service never installs,
// updates, or restarts anything on its own.
Item {
  id: root
  visible: false

  property var settings: ({})

  readonly property int refreshIntervalSec: settings
    && settings.refreshIntervalSec ? Number(settings.refreshIntervalSec) : 60

  Probe {
    id: probe
    intervalSec: root.refreshIntervalSec
  }

  // State mirrors, for anything the host lets look this service up.
  readonly property var status: probe.status
  readonly property var fleet: probe.fleet
  readonly property string source: probe.source

  function refresh() {
    probe.refresh()
  }
}
