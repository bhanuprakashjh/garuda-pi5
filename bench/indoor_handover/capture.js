'use strict';
// Only typed numeric fields and flags are copied. Do not pass through paths or strings.
function captureSummary(s) {
  const keys = ['left', 'right', 'accel', 'gyro'];
  const value = n => Number.isFinite(n) && n >= 0 ? n : null;
  const values = o => keys.map(k => value(o?.[k]));
  const counts = values(s?.counts), gaps = values(s?.sequence_gaps);
  if (!s || typeof s.complete !== 'boolean' || counts.every(n => n === null))
    throw Error('Choose the recorder session.json file');
  const peak = value(s.exposure_us_max_observed), limit = value(s.requested?.max_exposure_us);
  const issues = [];
  if (!s.complete || s.stopped_by !== 'time') issues.push('incomplete');
  if (counts.some(n => !n) || counts[0] !== counts[1]) issues.push('check stream counts');
  if (gaps.some(n => n !== 0)) issues.push('sequence gaps or unknown');
  if (!peak || !limit || peak > limit) issues.push('exposure unknown or over request');
  if (value(s.writer?.error_count) !== 0) issues.push('check writer');
  if (s.throttled_end !== 'throttled=0x0') issues.push('throttling flags or unknown');
  const summary = [
    'Capture metadata only', 'L/R/accel/gyro counts ' + counts.map(n => n ?? '?').join('/'),
    'gaps ' + gaps.map(n => n ?? '?').join('/'),
    'requested ' + (value(s.requested?.seconds) ?? '?') + ' s',
    'peak/request exposure ' + (peak ?? '?') + '/' + (limit ?? '?') + ' us',
    'peak ' + (value(s.temperature_c?.peak) ?? '?') + ' C',
    issues.length ? 'Review - ' + issues.join(', ') :
                    'No listed flags. Calibration and timing unverified.'
  ];
  return {text: summary.join(' | '), issues};
}
if (typeof module !== 'undefined') module.exports = captureSummary;
