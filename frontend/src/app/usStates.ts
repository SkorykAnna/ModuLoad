// Main time zone per US state; states split across zones are flagged so the user checks.
const zone = (codes: string, tz: string) => Object.fromEntries(codes.split(' ').map(code => [code, tz]));
export const STATE_TIMEZONES: Record<string, string> = {
  ...zone('CT DE DC FL GA IN KY ME MD MA MI NH NJ NY NC OH PA RI SC VT VA WV', 'America/New_York'),
  ...zone('AL AR IL IA KS LA MN MS MO NE ND OK SD TN TX WI', 'America/Chicago'),
  ...zone('CO ID MT NM UT WY', 'America/Denver'),
  AZ: 'America/Phoenix',
  ...zone('CA NV OR WA', 'America/Los_Angeles'),
  AK: 'America/Anchorage', HI: 'Pacific/Honolulu',
};
export const SPLIT_TIMEZONE_STATES = new Set('FL ID IN KS KY MI ND NE OR SD TN TX'.split(' '));
export const US_STATES = Object.keys(STATE_TIMEZONES).sort();
