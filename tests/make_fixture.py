"""Makes a fake Veikkaus day (Toto4 at 'Testirata') so the whole pipeline can be run offline.
python tests/make_fixture.py OUTDIR DATE [--results]"""
import json
import os
import random
import sys

out, date = sys.argv[1], sys.argv[2]
results = "--results" in sys.argv
random.seed(sum(map(ord, date)))
os.makedirs(out, exist_ok=True)


def w(path, data):
    json.dump(data, open(os.path.join(out, path.replace("/", "_") + ".json"), "w"))


w(f"cards/date/{date}", {"collection": [{"cardId": 1, "trackName": "Testirata", "country": "FI"}]})
races, pools = [], []
names = ["Aamutähti", "Bravo Boy", "Cool Runner", "Diesel", "Eetu", "Fiksu", "Gold Ace", "Hurja",
         "Iltarusko", "Jade", "Kaapo", "Lumikki"]
for n in range(1, 9):
    rid = 100 + n
    winner = random.randint(1, 10)
    races.append({"raceId": rid, "number": n, "startTime": f"{date}T{17 + n // 3:02d}:{(n * 20) % 60:02d}:00",
                  "startType": "CAR_START" if n % 2 else "VOLT_START", "distance": 2100,
                  "toteResultString": f"{winner}-{(winner % 10) + 1}-{(winner + 2) % 10 + 1}" if results else ""})
    pools.append({"poolId": 500 + n, "poolType": "VOI", "firstRaceId": rid})
    runners = []
    for no in range(1, 11):
        prev = []
        for k in range(5):
            prev.append({"shortMeetDate": f"{(k * 9 + 3) % 28 + 1}.11.", "result": random.choice(["1", "2", "3", "4", "6", "8", "x", "0"]),
                         "distance": random.choice([2100, 1609, 2600])})
        runners.append({"startNumber": no, "horseName": f"{names[(no + n) % 12]} {n}{no}", "driverName": f"Ajaja {no}",
                        "scratched": no == 10 and n == 6, "prevStarts": prev,
                        "handicap": 2100 + (20 if no > 8 else 0),
                        "stats": {"currentYear": {"starts": random.randint(4, 15), "position1": random.randint(0, 5)},
                                  "previousYear": {"starts": random.randint(0, 15), "position1": random.randint(0, 4)}},
                        "frontShoes": random.choice(["HAS_SHOES", "NO_SHOES"]), "rearShoes": "HAS_SHOES"})
    w(f"race/{rid}/runners", {"collection": runners})
    w(f"pool/{500 + n}/odds", {"odds": [{"runnerNumber": no, "probable": random.randint(250, 3000)} for no in range(1, 11)]})
pools.append({"poolId": 900, "poolType": "T4", "legs": [{"raceId": 105}, {"raceId": 106}, {"raceId": 107}, {"raceId": 108}],
              "minimumStake": 10})
pools.append({"poolId": 901, "poolType": "T5", "firstRaceId": 104, "minimumStake": 10})
w("card/1/races", {"collection": races})
w("card/1/pools", {"collection": pools})
if results:
    w("pool/900/payouts", {"collection": [{"correct": 4, "amount": 4310, "baseStake": 100}]})
