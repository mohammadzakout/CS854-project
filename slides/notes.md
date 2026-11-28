# Project talk, speaker notes

One section per slide. Read the slide, then read this. The last paragraph of the last section is the numbers card.

## Slide 1: Title

Title. One sentence of context: this is the project from the proposal on November 3, the one that asked what a fair scheduler should charge for KV memory, and when preempting a running request is worth it.

What changed since the proposal: we did not get the ECE GPUs in time, so every number in this talk comes from Ollama on my laptop with Llama 3.1 8B, and the scheduler runs in a simulator we wrote. I will say exactly what is measured and what is simulated, and there is a slide at the end on which results I trust and how much.

The one-line result: preemption with swap cuts everyone's waiting without changing anyone's share, and it is nearly free; the memory charge we proposed works as predicted and turns out to be a policy knob, not a fairness fix.

## Slide 2: 1.  The Problem

Section 1 is a recap for anyone who missed the proposal talk. The counter, the gap, the five configurations. Three minutes.

## Slide 3: VTC: Seat the Client With the Smallest Counter

VTC in one picture. Each client has a counter. When a request is admitted, its prompt tokens are added; every output token adds two. Whenever a seat in the batch frees up, the client with the smallest counter gets it. A client that was idle gets its counter lifted to the current minimum when it comes back, so it cannot cash in the time it was away.

Two things to remember for later. The weights, 1 and 2: we measured what the real costs are and they are not 1 and 2. And Appendix B.2: the paper itself says the counter can charge a profiled cost function instead of flat tokens. Our B.2 configuration is exactly that, fitted on our machine.

## Slide 4: What the Counter Cannot See: Memory Held Over Time

The gap from the proposal. The counter charges for work done, not for memory held. Client A's request is still running, in its decode phase. Its counter took its big jump at admission, when the prompt was charged, and now grows only a little per step; but the KV cache for its whole prompt stays in the pool for every one of those steps, until the last token. A is cheap in the counter and expensive in the pool. B has the smaller counter, VTC wants to seat B, and B physically cannot enter until A finishes.

The paper knows. Appendix C.3 says the fairness bound becomes loose when memory is occupied by running requests, and suggests preempting a request when the service gap is large. It is left as future work. We built both halves: a charge for memory held over time, and the preemption rule with a measured cost.

## Slide 5: Two Ideas, Five Configurations

The experiment design is the one from the proposal and it did not change. Five configurations so that each effect is isolated. One: flat tokens, the paper as published. Two: the B.2 profiled cost, which on our machine is GPU seconds. Three: B.2 plus preemption. Four: B.2 plus the memory term. Five: both.

Compare two against three to see what preemption alone does. Two against four for the memory term alone. Four against five for whether preemption still helps once memory is charged. The colours on this slide are the colours on every result slide: grey, blue, green, gold, red, always in this order.

## Slide 6: 2.  Setup

Section 2, how we did it, in seven short slides. The honest framing up front: costs are measured on a real model; the scheduler, the pool, the counters, and the preemption are simulated. If anyone wants to challenge a result, this is the section to challenge.

## Slide 7: Measurement 1: What a Prompt Token and an Output Token Cost

Measurement one. Ollama reports, for every call, how many prompt tokens it processed and how long, and how many output tokens and how long. Twenty-one calls, prompt lengths from 128 to 8K, three repeats each, and the prompt is fresh random words every time because Ollama caches the KV of the previous prompt and a repeated prefix would make prefill look free.

Left: prefill, the one-time cost of reading the prompt. 2.5 milliseconds per token, essentially a straight line; the quadratic attention term is invisible below 8K. An 8K prompt takes 21 seconds on this laptop. Remember 21 seconds, it is the unit for everything later.

Right: decode, the cost of each output token. 20.7 milliseconds per step with an empty cache, plus 0.63 milliseconds for every thousand tokens held in the KV cache. That slope is the physical meaning of memory held over time: every page you hold makes every step slower, for you and for everyone sharing the step.

The trap to avoid when someone asks about weights: alone, an output token looks eight times dearer than a prompt token. But in a batch the 20.7 milliseconds is one step for everyone. With six requests running, each one's output token costs about 3.5 ms plus its own KV read. So the expensive thing is the prompt. In the simulator a short request costs the GPU 0.7 seconds and a long one 28, a ratio of 40. Flat tokens price the same pair at 384 against 8,704, a ratio of 23.

Memory: 128 KB per token for this model, 2 MB per 16-token page, 1 GB for an 8K request. Computed from the model's layer count and head sizes, not guessed.

## Slide 8: Measurement 2: What a Short Request Pays for a Long Neighbour

Measurement two, the one the proposal called memory pressure. Ollama restarted with four parallel slots, so it batches requests the way a server does. Run A: a short client, 256 in, 64 out, ten requests back to back, alone. Run B: the same ten requests while a long client keeps an 8K request running the whole time.

Alone, a short request takes 0.9 seconds and decodes at 25 milliseconds per token. Next to the long one it takes 15 seconds. Two things are happening. Steady state: decode goes from 25 to 75 milliseconds per token, because the GPU now serves two sequences per step. And the stall: four of the ten requests landed while the long request was prefilling, and their decode averaged about a second per token, because a prefill iteration does not advance anyone else's decode. That stall is the latency mechanism from Direction 2 in the paper talk, measured on this laptop.

If asked about the spread: alone, the ten requests are tight, 0.7 to 1.2 seconds. Next to the long one they range from 1.6 to 26 seconds, and that is not noise, it is where in the long request's cycle each one landed: during its 8 seconds of decode you get in at once and see 50 to 78 milliseconds per token; during its 20 seconds of prefill you wait or stall. Only the steady-state part, the median, goes into beta, and the six steady-state values put beta within a factor of two, which is why we sweep it.

Beta comes from the steady-state part, the medians, not the mean. Slowdown 2.0, divided by the 520 pages the long request holds, is 0.0039 GPU-seconds per page-second, eight times what the decode slope alone predicted.

One honest note for the limits slide: the simulator assumes the fixed 20.7 ms is shared across the batch, which is how a server GPU behaves. This measurement says that on the laptop two sequences cost three times one, so the laptop batches worse than the simulator assumes. The simulator is modelling a server, calibrated on a laptop.

## Slide 9: The Simulator, Seen From Its Own Log

This is what the simulator does, drawn from its own log rather than described. First 45 seconds of the main workload, B.2 counter.

Top: every request is a bar. Hatched while its prompt is being prefilled, solid while it decodes. At time zero the six short clients each get one request in; they prefill together for three seconds and decode for one. At time four the first long request is admitted and prefills for 21 seconds; nothing else runs, because the second long client now has the smallest counter, its request does not fit, and VTC's admission stops there. At 32 the long request finishes and the second long request plus five shorts are admitted together, and they all show as prefilling for the whole 24-second iteration.

Bottom: two counters in GPU seconds. The long client's jumps by 21 the moment its request is admitted, because the prefill is charged at admission, then grows slowly during decode. The short client's barely moves. That jump of 21 is what the preemption threshold T is measured against later.

Facts to have ready: about 300 lines of Python, numpy only, four classes: Request, Client, GPU, Sim. It never runs the model. Each iteration lasts what Measurement 1 says, and a prefill iteration does not advance running decodes, as in vLLM without chunked prefill. Six sanity checks run before every experiment: eight identical clients get identical service in all five modes; a client alone has a counter equal to its own service; a request bigger than the pool is never admitted; a bursty client comes back lifted; T set to infinity reproduces the non-preempt modes to the last digit; a small T actually fires.

## Slide 10: One Iteration of the Scheduler

One iteration, in three steps. One: look at the counters and take the client with the smallest one; a client coming back from idle is lifted to the current minimum first. Two: does its head-of-line request fit in the free pages? Yes: admit it and prefill. No: stop, nobody enters this iteration, which is what VTC's Algorithm 1 does and is the head-of-line blocking you saw on the previous slide. In the preempt modes there is one more question: if the counter gap is above T and the blocking request is a long one, swap it out first. Three: charge the counter. The prefill at admission, then every decode step: the request's share of the step in GPU time, plus beta times pages times seconds if the memory term is on. The paper charges tokens instead, 1 and 2.

Then the batch runs one step, finished requests leave and free their pages, and the simulator logs how much service every client has had under all three definitions: tokens, GPU seconds, page-seconds.

## Slide 11: The Workload: Two Request Shapes, Drawn to Scale

The main workload, called mixed. Two request shapes drawn to scale. A long request: 8,192 prompt tokens, 256 output tokens, 528 KV pages, 21 seconds of prefill. A short request: 256 prompt, 64 output, 20 pages, 0.6 seconds of prefill. Six short clients, each keeping two requests in flight; two long clients, one in flight each. Closed loop: the next request is sent the moment one finishes, so every client is always waiting for something, which is the paper's overloaded setting. Runs are 30 simulated minutes.

The ratio to say: a long request is 32 times a short one in prompt tokens, 40 times in measured GPU time, and flat tokens price it at 23 times. That gap between 23 and 40 is finding one.

Three other workloads exist and are in the repo: uniform short, uniform long, and bursty mixed where the long clients are on for 40 seconds out of every 100. Uniform short is the sanity case where all five configurations must tie, and they do. Bursty gives the same ranking as mixed, so I only show mixed.

## Slide 12: The Pool: Room for One Long Request, Not Two

The pool, to scale. 640 pages of 16 tokens, 10K tokens, 1.25 GB of KV for this model. One long request takes 528 of them. So one long plus five shorts fill the pool, the second long request waits, and the sixth short client's requests wait.

This is deliberate. With a pool that holds both long requests at once there is no memory pressure and all five configurations produce the same schedule. We checked that; it is the last result slide. Everything in between is about the regime where a long request does not fit next to the rest, which is the regime Appendix C.3 is about.

## Slide 13: The Knobs, and Where Each Value Came From

Every knob on one slide, with where the value came from, so that nobody has to ask. Read down the third column: three values are measured, Measurement 1 and 2; three are chosen and swept, the pool, T, and M; one is computed and not measured, the swap cost; and the token weights are the paper's.

The one to defend: the swap cost. 1.06 GB at PCIe speed is 44 milliseconds. On the laptop a plain memory copy ran at 1 GB/s, so a real swap here would take a second. Either way it is far below the 21-second recompute, and finding four shows that only the recompute case breaks.

## Slide 14: How to Read the Result Slides

Before the results, how to read them. One metric per slide, five bars, always the same five configurations in the same five colours: grey is the paper as published, blue is B.2 GPU time, green adds preemption, gold adds the memory term, red has both. The bullet under each chart says which two bars to compare.

Three metrics. TTFT, time to first token: what a user waits before anything appears, averaged over a client's requests, and a request still waiting when the run ends counts as having waited until the end, so starvation cannot hide. Jain's index of the GPU time each client received: 1.0 means perfectly equal, 0.5 means a few clients got nearly everything. Throughput: tokens per second over everyone. We also record the paper's own metric, the largest service gap between two busy clients, under all three service definitions; those numbers are in the repo and in the report, and they tell the same story.

## Slide 15: 3.  Results

Section 3. Four findings and one control. Every number from here on is a 30-minute simulated run, long enough for each long client to get ten or more requests. Finding two is the one worth remembering. Finding three is the proposal's own prediction, and it came true.

## Slide 16: Finding 1: Tokens Give the Long Clients More Than Their Share

Finding one, the warm-up result. Grey is the paper as published, flat tokens. Blue is B.2, the counter charges fitted GPU seconds. Short clients' mean time to first token drops from 10.6 seconds to 8.8.

The reason is the ratio from the workload slide. In measured GPU time a long request costs 40 short ones; flat tokens say 23. So under flat tokens the long client's counter grows too slowly and it is admitted too often. The two long clients, a quarter of the clients, received 38 percent of the GPU under tokens and 26 percent under B.2, which is their fair share. Jain's index on GPU time goes from 0.91 to 1.00. The long clients' own TTFT goes up, 119 to 151 seconds, because they now wait for their turn like everyone else. The paper's own Appendix B.2 fixes this, and nobody had measured by how much on real hardware.

## Slide 17: Finding 1, Continued: Throughput Goes Up Too

Same comparison, throughput. 440 to 466 tokens per second, up 6 percent, because there are fewer 21-second prefill iterations during which nothing else moves. Six long requests fewer in thirty minutes, 26 against 20. Nothing else on this chart yet; the green, gold and red bars are the next findings.

## Slide 18: Finding 2: Preemption Changes When, Not How Much

Finding two, the one to remember. Green is B.2 plus the C.3 preemption rule with swap. Look at what did not change first: Jain's index on GPU time stays at 1.00, the long clients still get 26 percent of the GPU, they finish 19 requests instead of 20, and throughput is 463 against 466. Preemption did not move the shares at all.

What changed is waiting. The long clients' mean time to first token falls from 151 seconds to 73. The short clients' from 8.8 to 6.4. Both sides wait less, for the same amount of service. That is the distinction from the paper talk: VTC bounds how much each client gets, not when it gets it. Preemption fixes the when.

The cost: thirteen preemptions in thirty minutes, 1.1 seconds of swapping in total. At the laptop's copy speed it would be about 30 seconds, under two percent. Still cheap.

## Slide 19: Finding 2, Continued: The Shares Did Not Move

The same comparison on the share. Jain's index on GPU time is 1.00 with and without preemption: with the B.2 counter, VTC already gives each of the eight clients an equal share of GPU time over thirty minutes. Preemption does not take anything from the long clients, they finish 19 requests instead of 20 and that is within one request of noise. It only changes the order in which the same work is done. If someone asks why preemption is fair: because it does not change who gets how much.

## Slide 20: Why: Without Preemption, Long Requests Come in Pairs

The mechanism over ten minutes. Red is pages held by the long clients, green by the short clients, dashed line is the pool.

Top, B.2 without preemption. The two long clients have the same counter, so they reach the minimum together and their requests run back to back: two long episodes of about thirty seconds each, every 150 seconds or so. During each pair the short clients are stuck: the second long client has the smallest counter, its request does not fit, and VTC's admission stops at the first request that does not fit. Between the pairs the shorts have the pool to themselves.

Bottom, with preemption. When a short client is blocked and the gap is above T, the running long request is swapped out, the shorts run, and the long request comes back later with its KV restored in 44 milliseconds. The same amount of red, spread more evenly, which is why both sides wait less.

If asked: yes, skipping the blocked request and admitting shorts anyway would help the shorts too. That is a different scheduler, not VTC; we kept VTC's rule so the comparison is to the paper. It is the first follow-up on the last slide.

## Slide 21: Finding 3: The Memory Term Works, and It Is a Policy Knob

Finding three, idea one from the proposal, the memory term alone. Blue is Jain's index on GPU time received, gold is Jain's index on memory-time, page-seconds. At beta zero this is plain B.2: GPU time equal, memory-time very unequal, because a long request holds 528 pages for thirty seconds and a short one 20 pages for two.

As beta grows, the gold line rises and the blue line falls. At the measured beta, memory-time fairness is 0.93 and GPU-time fairness 0.94; the long clients finish 11 requests in thirty minutes instead of 20, and their share of the GPU drops from 26 to 15 percent. Short clients' TTFT falls from 8.8 to 7.2 seconds; the long clients' rises from 151 to 266.

This is what the proposal predicted in its last sentence: charging for memory makes the token gap worse and the memory gap better, and which scheduler looks fair depends on what you count as service. The measured beta makes a long request's memory cost the other clients about 60 GPU-seconds, twice its own 28 seconds of compute, so the charge roughly triples a long request's price. Beta is a policy knob: how much a client should pay for holding the pool. We measured one value of it; an operator would choose another.

## Slide 22: Finding 3, Continued: What the Long Clients Give Up

The price, on this chart. Blue, B.2: the long clients finish 20 requests in thirty minutes. Gold, with the memory term: 11. Their mean wait for a first token goes from 151 to 266 seconds, and that figure counts a request still waiting at the end of the run as having waited until the end, so it is not hiding anything.

Red, memory term plus preemption: 8 long requests, short clients' TTFT 5.6 seconds, long clients' TTFT 71 seconds. The most short-friendly configuration of the five, and the harshest on the long clients. Whether that is what an operator wants is a policy question; the simulator just makes the trade visible.

## Slide 23: Finding 4: Swap, Not Recompute, With T Above One Prefill

Finding four, the sensitivity to the threshold T, in units of one long prefill, 21 GPU-seconds. Green is swap, red is recompute, dashed is no preemption.

Swap: the rule fires at every T up to four prefills and throughput stays within two percent of the no-preemption line. At a quarter prefill it fires 70 times in thirty minutes and costs 6 seconds of swapping; at one prefill 18 times and 1.5 seconds; at eight prefills it never fires. The long clients' TTFT is 36 to 100 seconds across that range against 266 without preemption.

Recompute: up to two prefills it thrashes. The long request is admitted, pays 21 seconds of prefill, its counter jumps by 21 plus the memory charge, that exceeds T, a short client is blocked, so it is dropped and has to prefill again next time. It never finishes: zero long requests in thirty minutes, 297 seconds of GPU wasted on prefills that were thrown away.

Two conclusions. The preemption mechanism must be swap, which vLLM supports. And T must be above the largest single charge a counter can take, which is the same quantity Theorem 4.4's bound is built from, 2 times the max cost.

Who pays for the preemption, the third question from the proposal: charging the preempted client, the admitted one, or nobody gives short TTFT 5.6, 6.1 and 5.4 seconds, long TTFT 71, 60 and 58. A swap costs 44 milliseconds against counters measured in tens of seconds, so the choice barely registers.

## Slide 24: Control: With No Memory Pressure, VTC Never Decides

The control, and it surprised me. Sweep the pool from 9K to 24K tokens. Right of the second grey line both long requests fit together, so nothing is ever queued, the counter never has to choose, all configurations give the same schedule, and the batch itself decides who gets the GPU: the two long clients take 57 percent of it, Jain 0.57, and the short clients wait 16.8 seconds for a first token, worse than at any smaller pool.

Left of the line the pool forces a choice, VTC's counter does its job, GPU shares are equal, and preemption keeps the short clients at 6 to 8 seconds where plain B.2 sits at 9 to 12.

So memory pressure is not only where VTC's bound gets loose, as Appendix C.3 says; it is also where VTC's fairness actually operates. A work-conserving scheduler with a pool that fits everything is first-come-first-served in disguise.

## Slide 25: 4.  What We Learned

Closing section, three slides. Leave five minutes for questions.

## Slide 26: Summary

Summary, four sentences. One: charge GPU time, tokens over-serve long prompts. Two: preempt with swap; it changes when clients are served, not how much, and it is nearly free. Three: the memory term does what the proposal said; it is a knob that moves GPU time from long clients to short ones, and the two definitions of fair disagree about it. Four: swap, and keep the threshold above the largest single counter step.

If I have to cut one, cut four. If I have to keep one, keep two.

## Slide 27: Which of These to Believe, and Why

This slide is the answer to the question I would ask: which of these are real? Three columns: what each finding rests on, and how much I trust it.

One rests on measured costs plus one assumption, that a decode step is shared across the batch, the way a server GPU behaves. Measurement 2 showed the laptop batches worse than that. Direction right, exact ratio would shrink. Medium.

Two is the one I trust most: it holds at every threshold and every pool size we tried, the shares never move, and the swap cost would have to be a hundred times larger to matter. High.

Three: the direction is high, the trade appears at every beta. The size is medium, because beta is a price: we measured one value on one laptop, an operator would set it to taste.

Four: high, it follows from charging the prefill at admission.

And one thing to say before anyone asks: the first version of these results was wrong. A bookkeeping bug in how the simulator resubmitted requests made VTC's counter lift fire on clients that were never idle, which quietly handed the long clients extra service and hid the memory term's effect. It was found on November 27 by asking why the memory term did nothing, and every number in this talk is from after the fix. The sanity checks now include a test for it.

## Slide 28: Limits, and What Comes Next

Limits first, before anyone else lists them. The scheduler is simulated; prefill, decode, interference, and KV sizes are measured. Swap time is bytes over bandwidth. One model, one laptop, prompts up to 8K; on a server GPU prefill is ten times faster and batching is nearly free, so the ratios shift, but the mechanisms do not. We kept VTC's admission rule because it is the paper's algorithm; a skip-if-blocked variant is a ten-line change and the obvious next experiment.

Then questions. The numbers to have ready: 2.5 ms per prompt token; 20.7 ms per output step plus 0.63 per 1K held; a long request is 40 short ones in GPU time and 23 in tokens; 128 KB per token; 528 pages per long request; 640-page pool; 44 ms swap, 21 s recompute; short TTFT 10.6, 8.8, 6.4, 7.2, 5.6; long TTFT 119, 151, 73, 266, 71; long requests in 30 minutes 26, 20, 19, 11, 8; Jain on GPU time 0.91, 1.00, 1.00, 0.94, 0.93; a short request next to a long one, 0.9 to 15 seconds; beta 0.0039.

