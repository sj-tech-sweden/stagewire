import io
import zipfile

from .base import ConsoleExporter, ExportResult
from .common import render_inputs_csv, safe_filename
from .mixing_station_scene import patch_mixing_station_scene

_README = """Stagewire - Mixing Station scene export
=========================================

A Mixing Station .msz is a proprietary preset bundle. Stagewire does not build one
from scratch: import a scene you saved from your own Mixing Station (Show -> MS
Scenes -> share/export) as the base for THIS channel list, then export again.

Where to import the base
------------------------
Job workspace -> Import -> Mixing Station base (.msz). Pick the channel list the
scene belongs to and upload the file. The first export after that patches the
input channel names and colours into a copy of your base; every other field
(recall scopes, faders, EQ, routing) is left exactly as it was.

Important: edit the base scene's Scope in Mixing Station so only "Name" is
selected before saving it. Otherwise recalling the exported scene could reset
faders, EQ and gains.

The patch sheet in this ZIP (inputs.csv) lists what Stagewire would write, so you
can also copy the names across by hand if no base is available.
"""


class MixingStationSceneExporter(ConsoleExporter):
    key = "mixing_station_scene"
    label = "Mixing Station Scene (.msz)"
    description = (
        "Patches input channel names and colours into a Mixing Station scene "
        "imported for this channel list; otherwise returns a patch sheet."
    )
    media_type = "application/zip"
    file_extension = ".msz"

    def export(self, channel_list, channels, outputs) -> ExportResult:
        base = getattr(channel_list, "mixing_station_base_scene_content", None)
        if base:
            try:
                content = patch_mixing_station_scene(base, channels)
            except ValueError:
                # Keep the download useful even if the base has been replaced by
                # another preset type; the README explains how to fix it.
                content = None
            if content is not None:
                return ExportResult(
                    content=content,
                    filename=f"{safe_filename(channel_list.name)}-stagewire.msz",
                    media_type=self.media_type,
                )

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("inputs.csv", render_inputs_csv(channel_list, channels))
            zf.writestr("README.txt", _README)
        return ExportResult(
            content=buf.getvalue(),
            filename=f"{safe_filename(channel_list.name)}-mixing-station.zip",
            media_type="application/zip",
        )
