# NDD scaling results

[Offline explorer](explorer.html) · [Raw measurements](metrics.csv) · [Comparison CSV](comparison.csv) · [Run manifest](run.json)

Figures use medians of successful cold processes. Device memory is explicitly reserved GPU memory. Host RSS is a separate measurement. Failures appear in the CSV and explorer.

## N-Queens

[Measurements](nqueens/metrics.csv)

![Cold process wall time (s)](nqueens/figures/wall-time.png)

![Cold process wall time (s)](nqueens/figures/wall-time-log.png)

![Peak host RSS (MiB)](nqueens/figures/host-rss.png)

![Peak host RSS (MiB)](nqueens/figures/host-rss-log.png)

![GPU device reservation (MiB)](nqueens/figures/device-memory.png)

![Speedup over serial NDD (×)](nqueens/figures/speedup.png)

## Tic-Tac-Toe

[Measurements](tic-tac-toe/metrics.csv)

![Cold process wall time (s)](tic-tac-toe/figures/wall-time.png)

![Cold process wall time (s)](tic-tac-toe/figures/wall-time-log.png)

![Peak host RSS (MiB)](tic-tac-toe/figures/host-rss.png)

![Peak host RSS (MiB)](tic-tac-toe/figures/host-rss-log.png)

![GPU device reservation (MiB)](tic-tac-toe/figures/device-memory.png)

![Speedup over serial NDD (×)](tic-tac-toe/figures/speedup.png)

## Game of Life

[Measurements](game-of-life/metrics.csv)

![Cold process wall time (s)](game-of-life/figures/wall-time.png)

![Cold process wall time (s)](game-of-life/figures/wall-time-log.png)

![Peak host RSS (MiB)](game-of-life/figures/host-rss.png)

![Peak host RSS (MiB)](game-of-life/figures/host-rss-log.png)

![GPU device reservation (MiB)](game-of-life/figures/device-memory.png)

![Speedup over serial NDD (×)](game-of-life/figures/speedup.png)
