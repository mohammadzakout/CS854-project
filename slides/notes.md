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

The trap to avoid when someone asks about weights: alone, an output token looks eight times dearer than a prompt token. But in a batch the 20.7 milliseconds is one step for everyone, if the GPU shares it the way a server does. So the expensive thing is the prompt. In the simulator, in a batch of twelve, a short request costs the GPU 0.6 seconds and a long one 23, a ratio of 38. Flat tokens price the same pair at 384 against 8,704, a ratio of 23. If every sequence paid the full 20.7 ms instead, the ratio would be 15, below the token ratio. That 'if' is what finding 1 hangs on; there is a slide for it.

Memory: 128 KB per token for this model, 2 MB per 16-token page, 1 GB for an 8K request. Computed from the model's layer count and head sizes, not guessed.

## Slide 8: Measurement 2: What a Short Request Pays for a Long Neighbour

Measurement two, the one the proposal called memory pressure. Ollama restarted with four parallel slots, so it batches requests the way a server does. Run A: a short client, 256 in, 64 out, ten requests back to back, alone. Run B: the same ten requests while a long client keeps an 8K request running the whole time.

Alone, a short request takes 0.9 seconds and decodes at 25 milliseconds per token. Next to the long one it takes 15 seconds. Two things are happening. Steady state: decode goes from 25 to 75 milliseconds per token, because the GPU now serves two sequences per step. And the stall: four of the ten requests landed while the long request was prefilling, and their decode averaged about a second per token, because a prefill iteration does not advance anyone else's decode. That stall is the latency mechanism from Direction 2 in the paper talk, measured on this laptop.

If asked about the spread: alone, the ten requests are tight, 0.7 to 1.2 seconds. Next to the long one they range from 1.6 to 26 seconds, and that is not noise, it is where in the long request's cycle each one landed: during its 8 seconds of decode you get in at once and see 50 to 78 milliseconds per token; during its 20 seconds of prefill you wait or stall. Only the steady-state part, the median, goes into beta, and the six steady-state values put beta within a factor of two, which is why we sweep it.

Beta comes from the steady-state part, the medians, not the mean. Slowdown 2.0, divided by the 520 pages the long request holds, is 0.0039 per page-second, eight times what the decode slope alone predicts.

Say what beta is, precisely: a price, calibrated from one laptop experiment, not a measured physical cost of memory. Inside the simulator a long request slows everyone's decode step by about 25 percent, which would be a beta of 0.0005; the measured 0.0039 charges eight times that, because the laptop's slowdown bundles batching inefficiency and memory bandwidth contention. That is why the sweep starts at one eighth, the simulator's own value, and why finding 3 says 'knob' rather than '0.0039'.

One honest note for the limits slide: the simulator assumes the fixed 20.7 ms is shared across the batch, which is how a server GPU behaves. This measurement says that on the laptop two sequences cost three times one, so the laptop batches worse than the simulator assumes. The simulator is modelling a server, calibrated on a laptop.

## Slide 9: The Simulator, Seen From Its Own Log

This is what the simulator does, drawn from its own log rather than described. First 45 seconds of the main workload, B.2 counter.

Top: every request is a bar. Hatched while its prompt is being prefilled, solid while it decodes. At time zero the six short clients each get one request in; they prefill together for three seconds and decode for one. At time four the first long request is admitted and prefills for 21 seconds; nothing else runs, because the second long client now has the smallest counter, its request does not fit, and VTC's admission stops there. At 32 the long request finishes and the second long request plus five shorts are admitted together, and they all show as prefilling for the whole 24-second iteration.

Bottom: two counters in GPU seconds. The long client's jumps by 21 the moment its request is admitted, because the prefill is charged at admission, then grows slowly during decode. The short client's barely moves. That jump of 21 is what the preemption threshold T is measured against later.

Facts to have ready: about 300 lines of Python, numpy only, four classes: Request, Client, GPU, Sim. It never runs the model. Each iteration lasts what Measurement 1 says, and a prefill iteration does not advance running decodes, as in vLLM without chunked prefill. Twenty-one sanity checks run before every experiment: eight identical clients get identical service in all five modes; a client alone has a counter equal to its own service; a closed-loop client is never lifted and a genuinely idle one is; a request bigger than the pool is never admitted; T set to infinity reproduces the non-preempt modes on every field; a small T actually fires; a preempted request still produces exactly its tokens; GPU service equals prefill plus decode time; pages never exceed the pool; two runs give identical results.

## Slide 10: One Iteration of the Scheduler

One iteration, in three steps. One: look at the counters and take the client with the smallest one; a client coming back from idle is lifted to the current minimum first. Two: does its head-of-line request fit in the free pages? Yes: admit it and prefill. No: stop, nobody enters this iteration, which is what VTC's Algorithm 1 does and is the head-of-line blocking you saw on the previous slide. In the preempt modes there is one more question: if the counter gap is above T and the blocking request is a long one, swap it out first. Three: charge the counter. The prefill at admission, then every decode step: the request's share of the step in GPU time, plus beta times pages times seconds if the memory term is on. The paper charges tokens instead, 1 and 2.

Then the batch runs one step, finished requests leave and free their pages, and the simulator logs how much service every client has had under all three definitions: tokens, GPU seconds, page-seconds.

## Slide 11: The Workload: Two Request Shapes, Drawn to Scale

The main workload, called mixed. Two request shapes drawn to scale. A long request: 8,192 prompt tokens, 256 output tokens, 528 KV pages, 21 seconds of prefill. A short request: 256 prompt, 64 output, 20 pages, 0.6 seconds of prefill. Six short clients, each keeping two requests in flight; two long clients, one in flight each. Closed loop: the next request is sent the moment one finishes, so every client is always waiting for something, which is the paper's overloaded setting. Runs are 30 simulated minutes.

The ratio to say: a long request is 32 times a short one in prompt tokens, 38 times in fitted GPU time if the decode step is shared across the batch, 15 times if it is not, and flat tokens price it at 23 times. Where 23 sits relative to the real ratio is finding one.

The decision to declare, because every number depends on it: the paper's Algorithm 2 lifts a client's counter when it submits with nothing in the queue. A closed-loop client resubmits the instant its request finishes, so we treat it as continuously backlogged and never lift it; the theorem's guarantee is for clients backlogged throughout an interval, and that is these clients. Applying the lift literally at every resubmission would hand the long clients about half the GPU under every configuration. It is a choice, and it is in the report.

Three other workloads exist and are in the repo: uniform short, uniform long, and bursty mixed where the long clients are on for 40 seconds out of every 400, the one workload where the lift actually fires. Uniform short is the sanity case where all five configurations must tie, and they do. Bursty orders the short clients' TTFT the same way as mixed, so I only show mixed.

## Slide 12: The Pool: Room for One Long Request, Not Two

The pool, to scale. 640 pages of 16 tokens, 10K tokens, 1.25 GB of KV for this model. One long request takes 528 of them. So one long plus five shorts fill the pool, the second long request waits, and the sixth short client's requests wait.

This is deliberate. With a pool that holds both long requests at once there is no memory pressure and all five configurations produce the same schedule. We checked that; it is the last result slide. Everything in between is about the regime where a long request does not fit next to the rest, which is the regime Appendix C.3 is about.

## Slide 13: The Knobs, and Where Each Value Came From

Every knob on one slide, with where the value came from, so that nobody has to ask. Read down the third column: three values are measured, Measurement 1 and 2; three are chosen and swept, the pool, T, and M; one is computed and not measured, the swap cost; and the token weights are the paper's.

The one to defend: the swap cost. 1.06 GB at PCIe speed is 44 milliseconds. On the laptop a plain memory copy ran at 1 GB/s, so a real swap here would take a second. Either way it is far below the 21-second recompute, and finding four shows that only the recompute case breaks.

## Slide 14: How to Read the Result Slides

Before the results, how to read them. One metric per slide, five bars, always the same five configurations in the same five colours: grey is the paper as published, blue is B.2 GPU time, green adds preemption, gold adds the memory term, red has both. The bullet under each chart says which two bars to compare.

Four metrics. TTFT, time to first token: what a user waits before anything appears. It is stamped when the first token actually leaves, at the end of the first decode step, not at the end of the prefill; the difference matters once a request can be swapped out between the two, and the first version of this talk got that wrong for one configuration. The mean is over requests that got a first token, and the bar label says how many had not when the run ended, so starvation is visible without being averaged in. End-to-end latency, submission to last token, sits next to it, because the first token and the last token turn out to tell different stories. Jain's index of the GPU time each client received: 1.0 means perfectly equal, 0.5 means a few clients got nearly everything. Throughput: tokens per second over everyone. We also record the paper's own metric, the largest service gap over any interval in which two clients are both backlogged; those numbers are in the repo and in the report.

## Slide 15: 3.  Results

Section 3. Four findings and one control. Every number from here on is a 30-minute simulated run, long enough for each long client to get ten or more requests. Finding two is the one worth remembering. Finding three is the proposal's own prediction, and it came true.

## Slide 16: Finding 1: Tokens Misprice Long Prompts; GPU Time Gives Each Client Its Share

Finding one, the warm-up result. Grey is the paper as published, flat tokens. Blue is B.2, the counter charges fitted GPU seconds. Short clients' mean time to first token drops from 10.6 seconds to 8.8.

The reason is the ratio from the workload slide. With a shared decode step a long request costs 38 short ones in GPU time; flat tokens say 23. So under flat tokens the long client's counter grows too slowly and it is admitted too often. The two long clients, a quarter of the clients, received 38 percent of the GPU under tokens and 26 percent under B.2, which is their fair share. Jain's index on GPU time goes from 0.91 to 1.00. The long clients' own TTFT goes up, 120 to 162 seconds, because they now wait for their turn like everyone else. The paper's own Appendix B.2 fixes this. The next-but-one slide says what this result depends on.

## Slide 17: Finding 1, Continued: Throughput Goes Up Too

Same comparison, throughput. 440 to 466 tokens per second, up 6 percent, because there are fewer 21-second prefill iterations during which nothing else moves. Six long requests fewer in thirty minutes, 26 against 20. Nothing else on this chart yet; the green, gold and red bars are the next findings.

## Slide 18: Finding 1 Depends on How the GPU Batches; Findings 2 and 3 Do Not

This slide is here because of the review. Finding one's direction, that tokens over-serve long prompts, rests on the simulator's batching model: the 20.7 millisecond fixed cost of a decode step is paid once per batch and shared. That is how a server GPU behaves and it is the convention of the paper's own Appendix B.2, but we never measured it, and Measurement 2 says the laptop batches worse than that: two sequences cost three times one.

So the same grid was rerun with the opposite assumption, every sequence pays the full fixed cost. Hatched bars. Under flat tokens the long clients now get 19 percent of the GPU instead of 38: tokens under-serve them, because a long request is only 15 short ones in GPU time and tokens say 23. Finding one's sign flips.

What does not change: B.2 gives the long clients 26 percent, their fair quarter, under both models, which is the real point of finding one. Preemption leaves the share where it is under both. The memory term takes it to 12 to 15 percent under both. So the honest statement is: tokens misprice long prompts, in a direction that depends on the hardware; a profiled GPU-time counter gives the right share regardless.

## Slide 19: Finding 2: Preemption Serves the First Token Sooner, Not the Last

Finding two. Green is B.2 plus the C.3 preemption rule with swap. Look at what did not change first: Jain's index on GPU time stays at 1.00, the long clients still get 26 percent of the GPU, they finish 19 requests instead of 20, and throughput is 463 against 466. Preemption did not move the shares at all.

What changed is the first token. The long clients' mean time to first token falls from 162 seconds to 74. The short clients' from 8.8 to 6.5. That is the distinction from the paper talk: VTC bounds how much each client gets, not when it gets it. Preemption moves the when. The next slide says how far that goes, and it is less far than the first version of this talk claimed.

The cost: thirteen preemptions in thirty minutes, 1.1 seconds of swapping in total. At the laptop's copy speed it would be about 30 seconds, under two percent. Still cheap.

## Slide 20: Finding 2, Continued: Completion Time Does Not Move

The same comparison on the last token instead of the first. End-to-end latency, submission to the final token: the long clients' mean is 176 seconds without preemption and 181 with it. The short clients' is 10.3 seconds either way; their first token comes sooner and their remaining tokens come slower, because they get stalled by the swapped-in long request's return.

So this is what preemption does here: a long request is admitted 90 seconds sooner, produces a few tokens, is swapped out when a short client is blocked, sits on the CPU for 93 seconds on average, twelve of the nineteen were suspended at least once, and finishes at about the same time it would have anyway. The first version of this talk said 'both sides wait less'. That is true of the first token and false of the whole answer, and the review caught it. The honest sentence: preemption re-orders the same work so that everyone sees a first token sooner, without changing who gets how much or when they are done.

Jain's index on GPU time is 1.00 with and without preemption: with the B.2 counter, VTC already gives each of the eight clients an equal share over thirty minutes, and preemption takes nothing from anyone. If someone asks why preemption is fair: because it does not change who gets how much.

## Slide 21: Why: Preemption Frees 528 Pages While the Long Clients Are Ahead

The mechanism over ten minutes. Red is pages held by the long clients, green by the short clients, dashed line is the pool.

Top, B.2 without preemption. A running long request holds 528 of the 640 pages. One long plus five short requests fill the pool, so the sixth short client's requests, and the second long request, wait for space. The two long clients have the same counter, so they reach the minimum together and their requests run back to back: two episodes of about thirty seconds each. Between the pairs the shorts have the pool to themselves.

Bottom, with preemption. When a short client is blocked and the gap is above T, the running long request is swapped out, all twelve short requests run, and the long request comes back later with its KV restored in 44 milliseconds. The same amount of red, spread more evenly, which is why the first tokens come sooner.

What it is not, and the first version of this talk said it was: a head-of-line effect. VTC stops admitting at the first request that does not fit, and we checked a variant that skips a blocked request and keeps admitting. It changes nothing, because what binds is pool space, not the order of the queue: with 528 plus 100 pages in use there are 12 free, and a short request needs 20. Preemption helps by freeing pages, not by reordering the queue.

## Slide 22: Finding 3: The Memory Term Works, and It Is a Policy Knob

Finding three, idea one from the proposal, the memory term alone. Blue is Jain's index on GPU time received, gold is Jain's index on memory-time, page-seconds. At beta zero this is plain B.2: GPU time equal, memory-time very unequal, because a long request holds 528 pages for thirty seconds and a short one 20 pages for two.

As beta grows, the gold line rises and the blue line falls. At the measured beta, memory-time fairness is 0.93 and GPU-time fairness 0.94; the long clients finish 11 requests in thirty minutes instead of 20, and their share of the GPU drops from 26 to 15 percent. Short clients' TTFT falls from 8.8 to 7.2 seconds; the long clients' rises from 162 to 287.

This is what the proposal predicted in its last sentence: charging for memory makes the token gap worse and the memory gap better, and which scheduler looks fair depends on what you count as service. In the simulator a long request pays 57 GPU-seconds of memory charge on top of 23 of compute, three and a half times its price; a short one pays 0.3 on top of 0.6, about half again. The trade is monotone at every point of the sweep, including one eighth, which is the value the fitted decode slope alone would give. Beta is a policy knob: how much a client should pay for holding the pool. We calibrated one value of it on one laptop; an operator would choose another.

## Slide 23: Finding 3, Continued: What the Long Clients Give Up

The price, on this chart. Blue, B.2: the long clients finish 20 requests in thirty minutes. Gold, with the memory term: 11. Their mean wait for a first token goes from 162 to 287 seconds, end-to-end from 176 to 301.

Red, memory term plus preemption: 8 long requests, short clients' TTFT 5.7 seconds. The most short-friendly configuration of the five, and the harshest on the long clients, in a way the first version of this talk missed. A long request is admitted, charged its 21-second prefill plus 44 GPU-seconds of memory charge for holding 528 pages during that prefill, a jump of 65 against a threshold of 21. The next iteration a short request does not fit, the gap exceeds T, and the long request is swapped out with zero tokens produced. Nine of the eighteen preemptions are like that. It then sits on the CPU for 283 seconds on average, and its first token comes at 264 seconds, not the 71 the old TTFT definition reported, because the old definition stamped the end of the prefill. End-to-end is 371 seconds, 70 worse than without preemption. So in this configuration preemption is a regression for the long clients, and the fix is a line in the rule: do not preempt a request admitted in the previous iteration. That is the first follow-up. Whether the trade is what an operator wants is a policy question; the simulator makes it visible.

## Slide 24: Finding 4: Recompute Thrashes Below Two Prefills; Swap Does Not

Finding four, the sensitivity to the threshold T, in units of one long prefill, 21 GPU-seconds. Green is swap, red is recompute, dashed is no preemption. This is the memory-term-plus-preemption configuration.

Swap: the rule fires at every T up to four prefills and throughput stays within two percent of the no-preemption line. At a quarter prefill it fires 70 times in thirty minutes and costs 6 seconds of swapping; at one prefill 18 times and 1.5 seconds; at eight prefills it never fires. Throughput is the point here. For the long clients' latency the previous slide applies: at T up to two prefills the long request is swapped out right after admission, so its first token still comes at 260 to 340 seconds; only at four prefills, where the rule waits for a real gap, does it come at 89.

Recompute: up to two prefills it thrashes. The long request is admitted, pays 21 seconds of prefill, its counter jumps by 21 plus the memory charge, that exceeds T, a short client is blocked, so it is dropped and has to prefill again next time, and that recompute is charged to its own counter, which keeps it the maximum and the next victim. It never finishes: zero long requests in thirty minutes, 297 seconds of GPU wasted on prefills that were thrown away.

Two conclusions. With recompute, T must be above the largest single charge a counter can take, which is the same quantity Theorem 4.4's bound is built from; swap works at any T we tried. And the swap cost is computed from bytes and bandwidth, not measured: at the laptop's 1 GB per second it would be 20 seconds of swapping per half hour instead of 1, and the result holds.

Who pays for the preemption, the third question from the proposal: charging the preempted client, the admitted one, or nobody gives short TTFT 5.7, 6.2 and 5.4 seconds. A swap costs 44 milliseconds against counters measured in tens of seconds, so the choice barely registers.

## Slide 25: Control: With No Memory Pressure, VTC Never Decides

The control, and it surprised me. Sweep the pool from 9K to 24K tokens. Right of the second grey line both long requests fit together, so nothing is ever queued, the counter never has to choose, all configurations give the same schedule, and the batch itself decides who gets the GPU: the two long clients take 62 percent of it, Jain 0.57, and the short clients wait 16.5 seconds for a first token, worse than at any smaller pool.

Left of the line the pool forces a choice, VTC's counter does its job, GPU shares are equal, and preemption keeps the short clients at 6 to 8 seconds where plain B.2 sits at 9 to 12.

So memory pressure is not only where VTC's bound gets loose, as Appendix C.3 says; it is also where VTC's fairness actually operates. A work-conserving scheduler with a pool that fits everything is first-come-first-served in disguise.

## Slide 26: 4.  What We Learned

Closing section, three slides. Leave five minutes for questions.

## Slide 27: Summary

Summary, four sentences. One: charge profiled GPU time; tokens misprice long prompts, and which way depends on the hardware. Two: preempt with swap; it brings the first token forward for everyone, changes neither shares nor completion time, and is nearly free. Three: the memory term does what the proposal said; it is a knob that moves GPU time from long clients to short ones, the two definitions of fair disagree about it, and combined with preemption as written it parks long requests. Four: with recompute, keep the threshold above the largest single counter step.

If I have to cut one, cut four. If I have to keep one, keep three: it is the proposal's own prediction and it survived every variant the review tried.

## Slide 28: Which of These to Believe, and Why

This slide is the answer to the question I would ask: which of these are real? Three columns: what each finding rests on, and how much I trust it. An independent review on November 28 read the code, the raw data and the paper and reran the grid under other assumptions; this column is the result.

One rests on fitted costs plus the batching model, and the batching model decides the sign of the token error. Low confidence that tokens over-serve long prompts on a given machine; high confidence that a profiled GPU-time counter gives each client its share, because it does under both models.

Two: high that the first token comes sooner and that shares and completion time do not move. The size of the TTFT gain is partly an artifact of fixed request lengths, which make the twelve short requests finish in lockstep; with random lengths over three seeds the long clients' gain shrinks and the short clients' disappears.

Three: the direction is high, the trade appears at every beta and under every variant tried. The size is medium, because beta is a price: we calibrated one value on one laptop, an operator would set it to taste.

Four: high for recompute, it follows from charging the prefill at admission and the recompute to the victim. Swap did not fail at any threshold, so the first version's 'must use swap' was too strong.

And two things to say before anyone asks. The November 26 results had a bookkeeping bug: the simulator resubmitted requests one iteration late, VTC's lift fired on clients that were never idle, and that hid the memory term. Found November 27. Then the November 28 review found that the first version of this talk over-read three results: 'wait less' was first-token only, the combined mode's 71-second TTFT was really 264 because the old definition stamped the prefill, and the 'why' slide blamed queue order when pool space is what binds. Every number here is from after both corrections.

## Slide 29: Limits, and What Comes Next

Limits first, before anyone else lists them. The scheduler is simulated; prefill, decode, interference, and KV sizes are measured, on calls that produced 5 to 30 output tokens, not the 64 allowed. Swap time is bytes over bandwidth. One model, one laptop, prompts up to 8K; on a server GPU prefill is ten times faster and batching is nearly free, so the ratios shift, and finding 1's sign depends on exactly that. Two modelling choices are ours and declared: closed-loop clients are never lifted, and a client with a running request counts as backlogged. Fixed request lengths make the short clients finish in lockstep, which flatters finding 2.

Next: one line in the preemption rule, do not preempt a request admitted in the previous iteration, which removes the zero-token preemptions and the parking in the combined mode; random lengths as the main workload; a second model; and the report.

Then questions. The numbers to have ready: 2.5 ms per prompt token; 20.7 ms per output step plus 0.63 per 1K held; a long request is 38 short ones in GPU time with a shared step, 15 without, and 23 in tokens; 128 KB per token; 528 pages per long request; 640-page pool; 44 ms swap, 21 s recompute; short TTFT 10.6, 8.8, 6.5, 7.2, 5.7; long TTFT 120, 162, 74, 287, 264; long end-to-end 130, 176, 181, 301, 371; long requests in 30 minutes 26, 20, 19, 11, 8; long GPU share 38, 26, 26, 15, 13 percent; Jain on GPU time 0.91, 1.00, 1.00, 0.94, 0.93; a short request next to a long one, 0.9 to 15 seconds; beta 0.0039; pool that fits both long requests, 62 percent.

