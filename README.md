# Chester

Football paper picks. No real money, and no connection to any sportsbook or exchange.

Chester runs by itself in football season and stays awake when a lock or a final score is near. It previews the week's picks, locks them on game day, and grades them after the final score. Picks are in `data.json`, and every change to them is in this project's commit history.

- `chester.py`: the schedule, the three bots' rules, locking and grading
- `watch.py`: keeps Chester on time when GitHub's timer is late
- `model.py`: the NFL prediction model
- `history/`: past seasons the model learns from (nflverse)
- `index.html`: the page

Data: nflverse (lines, results, stats, injuries) and the National Weather Service (wind).

To run it by hand: Actions, Chester, Run workflow.
