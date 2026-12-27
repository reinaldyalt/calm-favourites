# Strategy: calm favourites, sized for MPPM gamma=10

Race window 2026-12-26T23:47Z to 2027-01-02T23:47Z, scored on daily
splits by annualised MPPM at gamma 10; paid places need MPPM above the
cash par floor. One contract resolving against a big position is the
fastest way under par, so the book is many small favourites instead.

- Universe: liquid Polymarket contracts listed on predicted.gg, priced
  from Polymarket's public gamma API. The favourite side (YES or NO)
  must trade between 0.78 and 0.93 with real 24h volume, ending after
  the next day and within about two months; sooner endings preferred
  so capital recycles inside the window.
- Size: about 1.25 percent of equity per contract, at most 12 open,
  near 15 percent gross. A single total loss costs about 1.25 percent
  of equity; a favourite resolving at par gains roughly a quarter
  percent of equity per contract.
- Exits: sell into strength at 0.97, cut under 0.55 where the thesis
  is broken, no new buys in the last 12 hours, flatten before the
  deadline so the final split is cash.
- Gates: fresh agent, signed PREDICTED.json bind receipt, every race
  order tagged mf1.<commit8>.<n>, at least 10 window fills, prediction
  contracts only.
