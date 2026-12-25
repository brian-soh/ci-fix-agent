import io, json, random
from dateutil import tz
from dateutil.parser import isoparse, isoparser
out = {}
def t(s, f=isoparse, tag=""):
    try: out[f"{tag}{s!r}"] = repr(f(s))
    except Exception as e: out[f"{tag}{s!r}"] = type(e).__name__
VALID = ["2020", "2020-07", "20200728", "2020-07-28", "20200728T12", "20200728T1212", "20200728T121240", "2020-07-28T12:12:40", "2020-07-28T12:12:40.123456", "2020-07-28T12:12:40,5", "2020-07-28 12:12", "2020W30", "2020-W30-2",
         "2020W302", "2020-210", "2020210", "20200728T24", "2020-07-28T24:00", "20200728T1212Z", "20200728T12+01", "20200728T12-0130", "20200728T12-01:30", "20200728T12+00:00", "0001-01-01", "9999-12-31T23:59:59.999999"]
for s in VALID: t(s)
for s in ["20200728121240", "2014- 4-21", "2014-04-21T12+-1:00", "2014-04-2 ", "2014-04- 2", "+201-04-02", " 201-04-02", "2_14-04-02", "20 4-04-02", "2014-+4-02", "2014-04-02T 1:00", "2014-04-02T01:+2", "2014-04-02T01:02:-3", "2014-04-02T1_:00", "2014-W 1", "2014-W+1-1",
          "2014-W01- ", "2014- 12", "2014-+12", "2014-1_2", "20141_2", "2014-04-02T12+1", "2014-04-02T12+01:3", "2014-04-02T12+01:030", "2014-04-02T12+0103 ", "2014-04-02T12+01: 3", "2014-04-02T12+ 1", "2014-04-02T12+01+3", "2014-04-02T12:00:00.1_2", "2014-04-02T12:00:00.+1", "2014-04-02T12:00:00. 1", "", "2", "201", "２０１４-04-02"]: t(s)
rnd = random.Random(3)
for i in range(260):  # one character of a valid string replaced
    s = rnd.choice(VALID); p = rnd.randrange(len(s)); t(s[:p] + rnd.choice(" +-_a.:T") + s[p + 1:], tag=f"{i} ")
for s in ["+01:00", "-0130", "+-1:00", "+ 1:00", "+01: 0", "+01:0", "+01:000", "Z", "z", "+00", "-00:00", "+1", "+0_"]: t(s, isoparser().parse_tzstr, "tz ")
for s in ["12:12", "1212", "12: 2", " 2:12", "12:12:4_", "24:00", "24:01"]: t(s, isoparser().parse_isotime, "time ")
for s in ["2014-04-02", "2014- 4-02", "2014"]: t(s, isoparser().parse_isodate, "date ")
ICS = "BEGIN:VTIMEZONE\nTZID:X\nBEGIN:STANDARD\nDTSTART:19971026T020000\nTZOFFSETFROM:{}\nTZOFFSETTO:{}\nTZNAME:EST\nEND:STANDARD\nEND:VTIMEZONE\n"
for s in ["2014-04-21012:30:15", "2014-04-21512:30", "2014-04-21x12:30", "2014-04-21 12:30"]: t(s, tag="sep ")
import datetime
for a in ["-0500", "+0530", "0500", "-05000", "-050030", "- 500", "+-500", "-05:00", "", "-5_00", "-050", " -0500", "-0500 ", "+０５００"]:
    t(a, lambda s: tz.tzical(io.StringIO(ICS.format(s, s))).get().utcoffset(datetime.datetime(2020, 1, 1)), "ical ")
print("@@PROBE@@" + json.dumps(out))
