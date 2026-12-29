# Blood Chapters

Map chapter markers through sponsor inserts and editorial cuts on an immutable source timeline. The Blood executable reads one trusted JSON timeline from standard input. It never opens media or publishes changes. Use [the timeline contract](TIMELINE.md) for supported units and bounds.

With [Blood 0.0.20 and Clang 18](../../docs/setup.md) on Ubuntu x86-64, run the following in this directory.

```sh
bash verify.sh
./chapters < example.json
```

The first line gives the final duration in ticks. Each subsequent line corresponds to one source marker. A removed marker needs editorial review. Treat any malformed input, nonzero exit, missing row or `invalid timeline` response as a failure. The process can exit successfully after printing the latter diagnostic.

```text
duration 185
chapter 0 0
chapter 30 45
removed 60
removed 70
chapter 90 95
chapter 150 155
```

## Try the text adapter

The optional Python 3.12 adapter handles whole-second timestamps followed by titles. Use m:ss for times shorter than an hour and h:mm:ss for longer times. Give inserts as a position and length, cuts as a start and end, each ordered on the source timeline. If any chapter is removed, the adapter stops before writing any titles.

```sh
printf '0:00 Opening\n0:30 Interview\n1:30 Wrap\n' | python3 text_adapter.py \
  --duration 3:00 --insert 0:30 0:15 --insert 1:30 0:20 --cut 1:00 1:30
```

Expected output:

```text
0:00 Opening
0:45 Interview
1:35 Wrap
```

Run `python3 test_chapters.py -v` through your test runner after building. The oracle reconstructs short synthetic timelines tick by tick. No private media or external APIs are required. Rate conversion, JSON metadata preservation and publisher-specific validation remain future work.
