"""Exact input field sets for the five standalone validators."""

FIELDS = {
    "caption": "duration_ms expected_cues max_cps cues",
    "clip": "duration_ms start end clip_ms cue_start cue_end mapped_start mapped_end",
    "audio": "channels expected_channels lufs_x10 target_x10 tolerance_x10 peak_dbtp_x10 max_peak_x10 longest_silence_ms max_silence_ms",
    "podcast": "duration_ms feed_duration_ms tolerance_ms enclosure_bytes actual_bytes last_chapter_ms last_transcript_end_ms",
    "sponsor": "duration_ms window_start window_end start end min_ms max_ms",
}


def check_record(record, fields):
    if not isinstance(record, dict) or record.keys() != set(fields.split()):
        raise ValueError(f"Expected fields: {fields}")
    for key, value in record.items():
        if key == "cues":
            if type(value) is not list:
                raise ValueError("cues must be an array")
            for cue in value:
                check_record(cue, "start end characters")
        elif type(value) is not int or not -(2**63) <= value < 2**63:
            raise ValueError(f"{key} must be a signed 64-bit integer")
