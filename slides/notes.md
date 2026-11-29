# Project talk, speaker notes

One section per slide. Read the slide, then read this. The last paragraph of the last section is the numbers card. Every number is generated from results/ by slides/build_talk.py.

## Slide 1: Title

Title. One sentence of context: this is the project from the proposal on November 3, the one that asked what a fair scheduler should charge for KV memory, and when preempting a running request is worth it.

What changed since the proposal: we did not get the ECE GPUs in time, so the costs come from Ollama running Llama 3.1 8B on a laptop, and the scheduler runs in a simulator we wrote. I will say exactly what is measured and what is simulated, and there is a slide near the end on which results to believe and how much.

The one-line result: a GPU-time counter gives each client its share; preemption with swap moves first tokens around but helps nobody finish sooner; the memory charge we proposed is a policy knob that works, under three conditions. Every result is a mean over 20 seeds of random request lengths.

## Slide 2: 1.  The Problem

Section 1 is a recap for anyone who missed the proposal talk. The counter, the gap, the five configurations. Three minutes.

## Slide 3: VTC: Seat the Client With the Smallest Counter

VTC in one picture. Each client has a counter. When a request is admitted, its prompt tokens are added; every output token adds two. Whenever a seat in the batch frees up, the client with the smallest counter gets it. A client that was idle gets its counter lifted when it comes back, so it cannot cash in the time it was away. Exactly when that lift applies turns out to matter a lot; there is a slide on it.

Two things to remember for later. The weights, 1 and 2, are a convention, not a measured cost. And Appendix B.2: the paper itself says the counter can charge a profiled cost function instead of flat tokens. Our B.2 configuration is exactly that, fitted on our machine.

## Slide 4: What the Counter Cannot See: Memory Held Over Time

The gap from the proposal. The counter charges for work done, not for memory held. Client A's request is still running, in its decode phase. Its counter took its big jump at admission, when the prompt was charged, and now grows only a little per step; but the KV cache for its whole prompt stays in the pool for every one of those steps, until the last token. A is cheap in the counter and expensive in the pool. B has the smaller counter, VTC wants to seat B, and B physically cannot enter until A finishes.

The paper knows. Appendix C.3 says the fairness bound becomes loose when memory is occupied by running requests, and suggests preempting a request when the service gap is large. It is left as future work. We built both halves: a charge for memory held over time, and the preemption rule, with swap or with recompute.

## Slide 5: Two Ideas, Five Configurations

The experiment design is the one from the proposal and it did not change. Five configurations so that each effect is isolated. One: flat tokens, the paper as published. Two: the B.2 profiled cost, which on our machine is GPU seconds. Three: B.2 plus preemption. Four: B.2 plus the memory term. Five: both.

Compare two against three to see what preemption alone does. Two against four for the memory term alone. Four against five for whether preemption still helps once memory is charged. The colours in this diagram are the proposal's; the result slides use grey, blue, green, gold and red for the five, in this order, and there is a legend slide just before the results.

## Slide 6: 2.  Setup

Section 2, how we did it. The honest framing up front: costs are measured on a real model, one request at a time; the scheduler, the pool, the counters, and the preemption are simulated. If anyone wants to challenge a result, this is the section to challenge.

## Slide 7: Measurement 1: What a Prompt Token and an Output Token Cost

Measurement one. Ollama reports, for every call, how many prompt tokens it processed and how long, and how many output tokens and how long. 21 calls on the M1 Max laptop on November 26: prompt lengths from 128 to 8K, three repeats each, a fresh random prompt every time because Ollama caches the KV of the previous prompt. Those calls asked for 64 output tokens but the model stopped after 5 to 30, because they were sent with an instruction; that is the profile the simulator still uses.

Left: prefill, the one-time cost of reading the prompt. 2.19 milliseconds per token plus a small quadratic term. An 8,192-token prompt takes 21.7 seconds. Remember that number: it is T_ref, the unit of the preemption threshold later.

Right: decode. The fit was redone on November 28 per decode interval, because Ollama's decode time covers one interval fewer than the tokens it reports, the first token comes out of the prompt pass. 22.9 milliseconds per interval, plus 0.67 milliseconds for every thousand tokens held in the KV cache. That slope is the physical meaning of memory held over time. Mean fit errors 3.4 and 4.9 percent, in sample.

The grey circles are the same profile run on an M4 Pro on November 28 with a new script in raw completion mode, so every call ran to its 64 tokens. 2.26 milliseconds per prompt token, 20.6 plus 0.66 per thousand held: close to the M1 Max fit. The simulator does not use these.

Memory: 128 KB per token for this model, 2 MB per 16-token page. Computed from the model's layer count and head sizes.

What is not here: any measurement of how cost changes with several sequences in a batch. Every call ran alone. The next slide is the only batch measurement we have.

## Slide 8: Measurement 2: What a Short Request Pays for a Neighbour

Measurement two, the one the proposal called memory pressure, and the one that changed most.

Left, the control run on November 28, on a second machine, an M4 Pro. Ollama with parallel slots, so it batches. A short client sends a 256-token prompt and reads 64 tokens, ten times in a row, three ways: alone; while another short request is always decoding next to it; while an 8K request is always running next to it. Each request ran to its cap, and the script records what the neighbour was doing. Medians of the decode interval, counting only requests whose neighbour was decoding: 25.3 milliseconds alone, 41.1 next to a short neighbour, 47.9 next to a long one. So most of the slowdown, 15.8 of the 22.6 milliseconds, 70 percent, comes from having a second sequence in the batch at all, whatever it holds. The long neighbour's memory adds 6.8 milliseconds, 27 percent of the time alone. Turned into a price per page-second, that is 0.00052; the decode fit's slope implies 0.00051 on that machine and 0.00047 on the M1 Max. Also from this run: two sequences cost 1.62 times one, between the simulator's shared step and fully additive batching; and a short request that overlapped the long prefill saw gaps of about 1.8 seconds, one prefill chunk, not a full stall, because the server interleaves. The simulator stalls everyone for a whole prefill. One run, one machine, seven to ten requests per cell.

Right, the November 26 run on the M1 Max, which is what beta was first calibrated on. Ten short requests alone, ten next to a long one. 4 of the 10 landed behind the long prefill and decoded at about a second per token, forty times slower; the other six did not. The median of that bimodal sample, divided by the 520 pages the long request holds, gives 0.0039 per page-second. It mixes a stall, a second sequence and memory, and it is about 8 times what holding memory costs by the decode fit.

So beta is a policy knob: how much a client should pay for holding the pool. 0.0039 is our reference price, the one every earlier result used, and the sweep runs from zero to four times it, including one eighth, which is about the hardware-implied value. Do not call it measured.

## Slide 9: The Simulator, Seen From Its Own Log

This is what the simulator does, drawn from its own log rather than described. First 75 seconds of the main workload, B.2 counter, seed 0.

Top: every request is a bar. Hatched from admission until its first output token, which leaves at the end of its prefill; solid while it decodes. At time zero the first long request and one request from each short client are admitted together. They are prefilled in one iteration of about 23 seconds, because a prefill iteration runs all the prompts admitted in it, and every first token leaves at its end. The short requests then decode for a couple of seconds and finish. When the long request finishes, the second long request and the next short requests are admitted, and the same thing happens again; after that the short clients cycle quickly while the long request decodes.

Bottom: two counters in GPU seconds. The long client's jumps by its whole prefill the moment its request is admitted, because the prefill is charged at admission, then grows slowly during decode. The short client's barely moves. That admission jump, at most 21.7 GPU-seconds, is what the preemption threshold T is measured against.

Facts to have ready: Python, four classes, Request, Client, GPU, Sim. It never runs the model. Each iteration lasts what Measurement 1 says, and a prefill iteration does not advance running decodes, as in vLLM without chunked prefill. 59 sanity checks run before the experiments: identical clients get identical service in all five modes; a closed-loop client is never lifted and a genuinely idle one is; T set to infinity reproduces the non-preempt modes; a preempted request still produces exactly its tokens; pages never exceed the pool; two runs with the same seed give identical results.

## Slide 10: One Iteration of the Scheduler

One iteration, in the order the simulator runs it, the strip at the top. New arrivals first. Then, in the preempt modes only, the preemption check. Then admission. Then the iteration's work, a prefill or a decode step. Then the tokens leave, at the iteration's end. Then the memory charge, in the memory modes. Then finished requests retire, and a closed-loop client resubmits at once.

Step one: take the client with the smallest counter that has a request waiting. A client coming back from idle is lifted to the smallest active counter first; a closed-loop client resubmitting the instant its request finished is not, which is our rule and has its own slide later.

Step two: does its head request fit in the free pages? Yes: admit it and prefill. No: stop, nobody enters this iteration, which is what VTC's Algorithm 2 does. In the preempt modes, before admitting: if that request does not fit and the largest counter is more than T ahead, swap out that client's biggest running request.

Step three: charge the counter. The prefill at admission; the first output token comes out of that prefill, so TTFT is stamped at the end of the prefill iteration. Then every decode step: the request's share of the step in GPU time, plus beta times pages times seconds if the memory term is on. The paper charges tokens instead, 1 and 2.

Because a request can now be parked right after its first token, TTFT alone can look good while the request sits still. So every result also reports end-to-end time and each request's largest gap between two tokens.

## Slide 11: The Workload: Random Lengths, 20 Seeds, Paired

The main workload, called mixed. Six short clients, each keeping two requests in flight; two long clients, one each. A short request has a 128 to 384 token prompt and 32 to 96 output tokens; a long one 6,144 to 8,192 and 128 to 384. Each length is drawn uniformly, per client, from a generator seeded with the seed and the client's number, at the moment the request is created. So under the same seed every client sends the same sequence of requests whatever the scheduler does, and two configurations can be compared seed by seed. Runs are 30 simulated minutes.

Why random lengths: the first version used identical lengths and one run per configuration. Then all twelve short requests moved in lockstep, a single extra preemption could halve a latency, and the preemption threshold sat exactly on one long prefill charge. Results depended on phase accidents. Now every configuration runs 20 seeds; I report the mean and standard deviation over seeds, percentiles pooled over every request of every seed, and paired differences: in how many of the 20 seeds the difference went each way. The fixed-length runs are kept only as a labelled legacy file and are not quoted.

Three other workloads exist: uniform short, the sanity case where all five configurations tie; uniform long; and bursty mixed, where the long clients are on for 40 seconds out of every 400, the one workload where they go idle and come back. They come up in finding 2.

## Slide 12: The Pool: Room for One Long Request, Not Two

The pool, to scale. 640 pages of 16 tokens, 10K tokens, 1.25 GB of KV for this model. A request reserves pages for its prompt plus its whole output limit when it is admitted. A long request takes 392 to 536 pages, so one long request plus a handful of short ones fill the pool, and two long requests never fit together.

This is deliberate. With a pool that holds both long requests at once there is no memory pressure and the configurations agree. That is the control slide at the end of the results. Everything in between is about the regime where a long request does not fit next to the rest, which is the regime Appendix C.3 is about.

## Slide 13: The Knobs, and Where Each Value Came From

Every knob on one slide, with where the value came from, so that nobody has to ask. Read down the third column: the costs are measured; the pool, T and M are chosen and swept; the swap cost is computed and not measured; beta is a price; the lift rule, the batching model and the prefill speed are modelling decisions, and each was also run the other way.

T_ref is the prefill of the largest prompt, 21.7 GPU-seconds: the largest single jump a counter can take at admission in the B.2 modes. With random prompt lengths the admission charge almost never equals T exactly, which removes the knife edge the fixed-length runs had.

The swap cost: a long request's KV is at most about a gigabyte; at PCIe speed that is 45 milliseconds. On the laptop a plain memory copy ran at 1.0 GB per second, so a real swap there would take about a second. The bandwidth sweep covers 1, 5 and 25 GB per second, and even at 1 the swapping adds up to 8.4 seconds per half hour.

## Slide 14: How to Read the Result Slides

Before the results, how to read them. Grey is the paper as published, blue is B.2 GPU time, green adds preemption, gold adds the memory term, red has both.

Every bar is a mean over 20 seeds with an error bar of one standard deviation across seeds. A pooled 95th percentile is computed over every finished request of every seed, so it has no error bar; it is hatched. When two configurations are compared, the panel says in how many of the 20 seeds the same-seed difference went down and in how many it went up. '20 of 20' means it never went the other way.

Four latency numbers. TTFT, time to first token, from the moment the client could send the request to the first output token, which leaves at the end of the prefill. End-to-end, to the last token: when the client has its whole answer. The largest gap between two consecutive tokens of one request, averaged over requests: this is where a request that was parked after its first token shows up. And time suspended, swapped out or dropped. Then shares: the fraction of GPU time the long clients received, and Jain's index over the eight clients, 1.0 when all got the same. Jain on memory-time uses page-seconds instead of GPU seconds.

## Slide 15: 3.  Results

Section 3. Five findings and one control. Every number from here on is a mean over 20 seeds of a 30-minute simulated run on the mixed workload unless I say otherwise. Finding 1 is the robust one. Finding 2 is mostly negative and I will present it that way. Finding 3 is the proposal's own prediction, and it holds, under conditions.

## Slide 16: Finding 1: A GPU-Time Counter Gives Each Client Its Share

Finding one. Grey is the paper as published, flat tokens. Blue is B.2, the counter charges fitted GPU seconds. Left: the share of all GPU time that went to the two long clients. Under tokens they get 0.33; under B.2 0.26, which is their fair quarter, two clients of eight. Jain's index on GPU time goes from 0.96 to 1.00.

Why: a long request's prefill dominates its cost, and tokens price it below what it costs the GPU under this cost model. With tokens the long clients' counters grow too slowly and they are admitted too often.

Right: in this configuration the short clients' mean time to first token drops from 4.74 to 3.40 seconds, lower in 20 of 20 seeds. The long clients pay: their end-to-end time goes from 124 to 156 seconds and they finish 22.0 instead of 27.9 requests in half an hour, because they now wait their turn like everyone else. The next slide says which of these two panels survives a change of hardware model. Only the left one does.

## Slide 17: Finding 1, Continued: Shares Hold, Latencies Depend on Hardware

Two assumptions in the cost model are not measured. First, batching: the simulator charges the fixed part of a decode step once per batch, shared, the way a server GPU behaves and the convention of Appendix B.2. The control run measured 1.62 times one sequence for two, so the truth on that machine is somewhere between shared and fully additive. Second, prefill speed: prefill is most of the simulated GPU time, at laptop speed. A server GPU prefills much faster.

So the grid was rerun four ways: laptop or ten times faster prefill, shared or additive decode step. Left panel, the long clients' share. B.2 gives them 0.25 to 0.26 in all four. Tokens give them 0.33 in the main model, 0.19 with an additive step, 0.25 with fast prefill and a shared step, 0.09 with both changed. So tokens can over-serve or under-serve the long clients depending on the hardware; a profiled GPU-time counter gives each client its share regardless.

Right panel, short clients' TTFT. Main model: 4.74 under tokens, 3.40 under B.2. Additive step: 7.67 and 11.55, B.2 is worse. Fast prefill, shared step: 1.01 and 1.01, no difference. Fast prefill, additive: 3.67 and 10.84. So the robust statement is about shares, not about who waits less.

## Slide 18: Finding 2: Preemption Moves the First Token, Not the Finish

Finding two, B.2 against B.2 plus the C.3 preemption rule with swap, at T equal to one long prefill. This is mostly a negative result, so I will say what does not change first.

The short clients: mean TTFT 3.40 seconds without preemption, 3.47 with it; the paired difference is +0.06 seconds, lower in 7 seeds and higher in 13. Their end-to-end time moves by -0.01 seconds. The long clients' share of the GPU is 0.26 and 0.26, Jain's index 1.00 and 1.00. Nothing about who gets how much changes.

What changes is when the long requests get their tokens. Their first token comes 25.5 seconds earlier on average, 133 to 107, in 20 of 20 seeds. Then comes a pause: the mean of each request's largest gap between two tokens goes from 1.3 to 27.6 seconds, worse in 20 of 20 seeds, and the pooled 95th percentile of that gap from 1.9 to 174. Mean completion time does not move: 156 and 156 seconds, a difference of +0.7, lower in 10 seeds and higher in 10. The tail gets heavier: pooled p95 of end-to-end 225 against 311 seconds.

The cost is small: 4.0 preemptions and 0.3 seconds of swapping per half hour.

This holds on the mixed workload. On the others it is different, from the paired file. With bursty long clients, preemption does help the short clients: TTFT 2.45 to 2.10 seconds, lower in 20 of 20 seeds, end-to-end 0.55 seconds shorter. It pays for that with the long clients' service: their GPU share goes from 0.18 to 0.13, lower in 20 of 20 seeds, they finish 11.0 requests instead of 14.2, their end-to-end is 21.7 seconds longer (20 of 20), and Jain on GPU time drops from 0.96 to 0.93. So there it is neither free nor share-neutral. With only long clients it is a pure loss in completion: first token 188 to 89 seconds, but end-to-end 10.2 seconds longer in 20 of 20 seeds and 4.4 fewer requests finished.

The first version of this talk claimed a first-token gain for the short clients as well. That came from the lockstep of identical lengths; with random lengths the short clients' gain on the main workload is gone.

## Slide 19: Finding 2, Seen on One Seed: The Long Clients Trade Places

The mechanism on one seed, seed 0, the first ten minutes. Dark and light red are the pages held by the two long clients, green by the short clients, the dashed line is the pool. The black ticks on the lower panel are iterations that swapped a request out or back in.

Top, without preemption, the two long clients alternate: one long request runs to completion, then the other, then the pool goes to the short clients until the long clients' counters are the smallest again.

Bottom, with preemption. In this seed, the client the rule protects is the other long client. Its counter is far below the running long client's, its request does not fit, so the running long request, which is close to finishing, is swapped out, and the other long request is admitted. The swapped-out request comes back two to three minutes later, at the next tick, for its last few tokens. That is the 'first token earlier, then a pause' of the previous slide: one long client starts sooner, the other one waits longer for its last tokens, and the short clients see the same pool as before.

Across all seeds not every preemption is of this kind; in some a short client is the one protected. But on this workload the net effect on the short clients is zero, as the paired numbers show.

## Slide 20: Finding 2, Continued: The Rule Is Active Only in a Narrow Band of T

T was only swept for the combined mode before; now it is swept for both preemptive modes, with swap and with recompute. This is B.2 plus preemption. The x axis is T in units of T_ref, 21.7 GPU-seconds, the largest admission charge.

Left: how often the rule fires. From 1.5 T_ref up, never, and the results are exactly those of B.2. At T_ref, 4.0 times in thirty minutes. At a quarter of T_ref, 22.2 times, and 20.4 of those hit a long request that had only its prefill token, because one admission charge already exceeds T.

Middle and right: the lower T, the earlier the long clients' first token and the later their last. At a quarter of T_ref their TTFT is 28 seconds and their end-to-end 168; below T_ref end-to-end is 166 to 168 seconds against 156 without preemption. So there is no setting of T at which preemption helps completion on this workload; it only trades first tokens against completion.

With recompute, the red dashed line, low T is a collapse: the arrows are off the scale, and finding 5 is about that.

Swapping itself is cheap. The bandwidth sweep at 1 GB per second, the laptop's copy speed, adds up to 8.4 seconds of copying per half hour, and long end-to-end is 160 seconds.

## Slide 21: Finding 3: The Memory Term Is a Policy Knob

Finding three, idea one from the proposal, the memory term alone: B.2 against B.2 plus the memory charge.

At the reference price, beta 0.0039: the short clients' TTFT goes from 3.40 to 1.88 seconds, lower in 20 of 20 seeds; the long clients' end-to-end from 156 to 274, 119 seconds longer in 20 of 20 seeds; they finish 11.7 requests in half an hour instead of 22.0, fewer in 20 of 20 seeds. Their share of the GPU goes from 0.26 to 0.14.

Left panel: the two definitions of fair. Jain on memory-time, page-seconds, rises from 0.68 to 0.93; Jain on GPU time falls from 1.00 to 0.94. At four times the price, 0.98 and 0.90. Every step of the sweep moves all three curves the same way. This is what the proposal predicted in its last sentence: which scheduler looks fair depends on what you count as service.

Now the size. The reference price is about 8 times what holding memory costs by the decode fit. At one eighth of it, the hardware-implied price, the long clients finish 18.3 requests instead of 22.0, Jain on memory-time is 0.76, and short TTFT is 2.74 seconds. The direction is the same, the effect much smaller. Beta is a knob: how much an operator wants to charge for holding the pool. The next slide gives the other two conditions.

## Slide 22: Finding 3, Continued: Three Conditions

Finding three carries three conditions, and they belong in the same sentence as the result.

The price, from the last slide: our reference beta is about 8 times the hardware-implied one.

Memory pressure: the memory term only acts when the pool forces a choice. At 768 pages and above, B.2 and B.2 plus memory give the same results; at 768 the long clients' share is 0.38 and 0.38. That is the control slide.

The lift rule, this chart. VTC's Algorithm 2 lifts a client's counter whenever a request arrives and the client has nothing in the waiting queue. A closed-loop client resubmits the instant its request finishes, so by the letter it is lifted at every resubmission. Our simulator treats a client with a running request as backlogged and never lifts a closed-loop client; that is a modelling decision, declared. The solid bars are our rule, the main grid: the long clients get 0.13 to 0.33 of the GPU depending on the mode. The hatched bars are the letter of Algorithm 2: 0.40 to 0.50 in every mode, and the memory term barely moves them, 0.47 to 0.46. So every share in this talk depends on the lift rule, and the memory term's effect needs ours.

## Slide 23: Finding 4: Memory Term Plus Preemption Parks Long Requests

Finding four: B.2 plus memory against both. On the first token the combined mode looks like the best configuration in the talk: long TTFT 56 seconds against 254, lower in 20 of 20 seeds. On the last token it is worse: end-to-end 329 against 274 seconds, 54 seconds longer in 20 of 20 seeds, and the long clients finish 9.9 requests instead of 11.7.

Why: a long request is admitted and charged its prefill plus the memory charge for the pages it holds during that prefill, a jump well above T. The next iteration a short request does not fit, the gap exceeds T, and the long request is swapped out, often with only its first token: 10.0 of the 23.9 preemptions per run. It then sits on the CPU for 248 seconds on average; the mean largest gap between two of its tokens is 165 seconds. The short clients do not gain anything from it: their TTFT is 1.88 and 1.86 seconds.

The obvious fix, do not evict a request until it has produced some tokens, does not work: protecting the first 8 or 32 tokens gives end-to-end 324 and 327 seconds, and the largest gap grows to 169 and 180. The request is simply evicted a few tokens later. The problem is the rule plus a counter that jumps by more than T at admission.

## Slide 24: Finding 5: Recompute Thrashes Below the Admission Jump

Finding five. Two ways to preempt: swap the KV out to host memory, or drop it and recompute the prefill on readmission. Left: long requests finished in thirty minutes against T, both preemptive modes, swap solid, recompute dashed.

With recompute, when T is below the admission jump, a long request is admitted, pays its prefill, its counter jumps past T, a short client is blocked, the long request is dropped, and on readmission it pays the whole prefill again. B.2 plus preemption: 0.90 to 0.95 long requests finish per run at T up to three quarters of T_ref; at T_ref itself, 15.7 with a standard deviation of 4.3, some seeds collapse and some do not. The combined mode collapses up to twice T_ref, 0.45 requests, because its admission jump also contains the memory charge for the pages held during the prefill; at four times T_ref, 7.2.

Right: who pays for the preemption, the question from the proposal. With recompute, charging the victim, the admitted client or nobody gives 0.45, 0.60 and 0.60 long requests: the collapse is the same, so 'the victim pays' is not its cause. With swap the choice barely registers, 9.9 to 10.2.

The rule of thumb: with recompute, T must be above the largest single charge a counter can take at admission; with swap the threshold matters for latency, not for whether anything finishes.

## Slide 25: Control: Without Memory Pressure, VTC Never Decides

The control. Sweep the pool from 560 to 1,536 pages for B.2, B.2 plus preemption and B.2 plus memory.

From 1,296 pages, two long requests and the short ones fit together. Nothing waits for memory, the counter rarely has to choose, and the swept modes agree. Preemption still fires about 2.4 times per run there, so 'agree' rather than 'identical'. The batch itself decides who gets the GPU: the long clients take 0.55 of it, Jain 0.67, more than half for two clients of eight.

Between 768 and 1,024 pages the short requests rarely wait for memory, their TTFT is 1.10 to 1.33 seconds, but the two long requests still cannot run together, so the long clients' TTFT stays at 55 to 72 seconds against 19.8 at 1,296. The memory term changes nothing there: it only acts when the pool forces a choice.

So memory pressure is not only where VTC's bound gets loose, as Appendix C.3 says; it is also where VTC's counter actually operates. A work-conserving scheduler with a pool that fits everything is first come, first served.

## Slide 26: 4.  What We Learned

Closing section, four slides. Leave five minutes for questions.

## Slide 27: Summary

Summary, four sentences. One: charge profiled GPU time; it gives each client its share under every hardware model we tried, while tokens err one way or the other depending on the hardware. Two: preemption with swap, as Appendix C.3 suggests, does not make anyone finish sooner on the main workload; it moves first tokens and adds pauses. Three: the memory term does what the proposal said, it is a knob that moves service from long clients to short ones, and it needs memory pressure and our lift rule, and its size depends on the price. Four: combined with preemption it parks long requests, and recompute with a low threshold thrashes.

If I have to keep one, keep one: it is the only one that held under every variant. If I have to keep two, add three with its conditions.

## Slide 28: Which of These to Believe, and Why

This slide is the answer to the question I would ask: which of these are real? What each finding rests on, and how much I trust it.

One: high confidence that a profiled GPU-time counter gives each client its share; it does under all four hardware models. Low confidence in anything about which way tokens err or who waits less, because those flip between hardware models.

Two: high on the main workload, from 20 seeds and paired differences: the short clients are unchanged, completion time is unchanged, first tokens move. It is workload-dependent: with bursty long clients preemption does help the short clients, 2.45 to 2.10 seconds, but by taking service from the long clients, share 0.18 to 0.13; with only long clients it only costs completion time. And the rule is active only in a narrow band of T.

Three: high for the direction, under two conditions, memory pressure and our lift rule. Low for the size, because beta is a price we chose, about eight times the hardware cost, and the effect at the hardware price is much smaller. Under the letter of Algorithm 2 it mostly disappears.

Four and five: high, for the rule as written; they follow from charging the prefill at admission.

The control and the lift rule: high, and the lift rule is the decision every share in this talk depends on.

## Slide 29: What Changed Since November 26

One slide on how we got here, because the numbers in this talk are not the ones in the first draft, and anyone who saw that draft deserves to know why.

November 26: the first measurements and the first results. November 27: a bookkeeping bug. Closed-loop clients were resubmitted at the start of the next iteration, so clients that finished together all looked idle for an instant and VTC's lift raised them to the busiest counter. That hid the memory term. Fixed, with a sanity check.

November 28, an audit of the code, the data and the paper found the simulator correct and three statements of the talk wrong: how the first token was stamped in one configuration, a 'why' slide that blamed queue order when pool space is what binds, and a latency claim that only held for the first token.

Then two more reviews the same day found deeper problems in the experiment design. Identical request lengths had put the twelve short requests in lockstep, so results depended on phase accidents; the threshold T sat exactly on one admission charge; beta had been presented as measured; the lift rule's consequences were not in the results; and the hardware model's assumptions were not tested. The redesign: random lengths with seeded generators, twenty seeds, paired comparisons, the first token at the end of the prefill, T swept for both preemptive modes, a control measurement on a second machine, both lift rules, and a hardware sweep.

What it changed in this talk: finding 2 used to claim that preemption shortens waiting on both sides; it does not. Finding 1 used to be about who is over-served by tokens; now it is about shares. Finding 3 kept its direction and gained three conditions.

## Slide 30: Limits, and What Comes Next

Limits first, before anyone else lists them. The scheduler is simulated. The costs are single-request measurements: nothing calibrates how cost grows with the batch, and the one control run says two sequences cost 1.62 times one, where the main model assumes about one. A prefill iteration stalls every running decode for its whole length; real servers interleave or chunk prefill, and the control run saw gaps of about 1.8 seconds rather than full stalls. The swap time is computed from bytes and bandwidth, not measured.

Modelling choices that change results, each run both ways where we could: the lift rule, which decides every share; the batching model and the prefill speed, which decide finding 1's latencies; one pool size as the main operating point, with a sweep; closed-loop clients with fixed concurrency. Beta is a reference price, about eight times the hardware cost.

Next: a cost model calibrated on batches; chunked prefill in the simulator; a preemption rule that does not evict a request right after admission, together with a counter that does not jump past T at admission; and the report on December 15.

Then questions. Numbers card (all from results/, mixed workload, mean over 20 seeds; order flat, B.2, B.2 + preempt, B.2 + memory, B.2 + both): short TTFT 4.74, 3.40, 3.47, 1.88, 1.86 s; long TTFT 102, 133, 107, 254, 56 s; long end-to-end 124, 156, 156, 274, 329 s, pooled p95 161, 225, 311, 518, 448 s; long largest gap between tokens 1.3, 1.3, 27.6, 1.3, 165 s; long requests finished in 30 minutes 27.9, 22.0, 21.9, 11.7, 9.9; long GPU share 0.33, 0.26, 0.26, 0.14, 0.13; Jain on GPU time 0.96, 1.00, 1.00, 0.94, 0.93; Jain on memory-time 0.58, 0.68, 0.68, 0.93, 0.95; preemptions per run 4.0 and 23.9. Costs: prefill 2.19 ms per prompt token, T_ref 21.7 GPU-s; decode 22.9 ms + 0.67 ms per 1K held; 128 KB per token; pool 640 pages. Control run: 25.3, 41.1, 47.9 ms per decode interval alone, next to a short, next to a long neighbour. β reference 0.0039, hardware-implied 0.00047. Under Algorithm 2's lift the long clients get 0.40 to 0.50; at 1,296 pages 0.55.

