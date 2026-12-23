# crowdsmart-mcp

An MCP server for CrowdSmart. It connects an MCP client (for example Claude Desktop, Claude Code, Cursor or Hermes) to the CrowdSmart research platform (csgcip). It authenticates with your own CrowdSmart API key.

The server has 115 tools in ten toolsets. It offers 42 of them unless you turn on more: see [Toolsets](#toolsets). The tools cover four workflows:

- Knowledge Agents that answer questions from their documents.
- Jams in which Knowledge Agents and people discuss a topic.
- Knowledge Model Agents (KMAs) that forecast the cases of a domain. The default toolsets read them. The toolsets that build KMAs and work their cases are ones that you turn on.
- Models: run a model version on evidence and fetch the run's receipt. These tools are in a toolset that you turn on.

The server does not cover the rest of the platform. See [Scope](#scope).

The tools follow the platform as it was at revision `168c7fcb` (22 December 2026). `GET /api/health` on the platform gives the revision that is deployed.

## Tools

Each tool tells the client what it does to your CrowdSmart data (MCP tool annotations):

| Effect | Meaning |
|---|---|
| Reads | Changes nothing |
| Adds | Adds a record, for example a document, a Jam or a freeze |
| Replaces | Replaces or deletes settings, a document, a review, a case's date or a build, or applies a correction that changes what counts |
| Queues | Changes nothing that you see, but can queue model calls on CrowdSmart's worker. A repeated call queues nothing new |

Some tools publish, accept, freeze, send email or state something for a person. An agent that uses these tools does so only when the user decides it in the conversation. Each such tool says so in its description.

### Knowledge Agents

These tools are in the `knowledge_agents` toolset, which is on by default. A Knowledge Agent answers questions from its own documents.

| Tool | What it does | Effect |
|---|---|---|
| `list_my_communities` | Lists your communities and your default community. A new agent or Jam goes into a community | Reads |
| `list_community_members` | Lists the members of a public community, or of a private one you belong to, with their roles and emails. Knowledge Agents shared with the community are not members | Reads |
| `list_knowledge_agents` | Lists your agents and the agents shared with you | Reads |
| `create_knowledge_agent` | Creates a private agent with no documents | Adds |
| `update_knowledge_agent` | Changes the name, headline, instructions, mode or model of your agent, or the two settings of its causal map | Replaces |
| `set_knowledge_agent_visibility` | Sets who can ask your agent, and read its documents and its causal map | Replaces |
| `ask_knowledge_agent` | Asks an agent a question. The answer cites the agent's documents and has a confidence score. With `as_of`, it answers only from the documents published on or before that day. With `verbose`, it also shows the evidence checks, passage counts and settings | Adds the question to the agent's history and to yours |
| `list_documents` | Lists the documents of an agent | Reads |
| `read_document` | Returns the text of a document, for example to check a citation | Reads |
| `upload_document` | Uploads a file from this computer to your agent, then waits for its text | Adds |
| `get_document_status` | Shows whether the text of an uploaded document is ready, or why it failed | Reads |
| `add_text_document` | Adds text with its source (URL, author, date) to your agent | Adds |
| `list_document_dates` | Lists the publication date of each document of an agent, or why it has none | Reads |
| `set_document_publication_date` | States or withdraws the publication date of a document of your agent, with the reason. A KMA admits case evidence by this date | Replaces |
| `delete_document` | Deletes a document from your agent. You cannot undo this | Replaces |
| `check_corpus_quality` | Finds damaged documents: broken lines, garbled OCR, split words and near-duplicates | Reads |
| `get_knowledge_agent_causal_map` | Shows the causes and effects that an agent's documents claim, with the quote behind each claim | Reads |
| `get_answer_claims` | Shows the causal claims behind one answer: those at the passages it cites, and those at the concepts the question names | Reads |
| `get_agent_history` | Shows the history of your agent, or your own: questions, Jam responses, reviews and changes, newest first | Reads |

In a generative answer, a sentence that ends with a citation such as `[1]` is evidence. CrowdSmart checked it against passage 1, or shows the exact words of the passage. A sentence without a citation is the agent's own reasoning. CrowdSmart does not check it against the passages. The API calls passages "chunks".

A citation with `jam_claim` is not a document. It is a claim that a person or another agent made in a Jam, offered by its author: see [Jam claims](#jam-claims). `read_document` cannot check it.

Set `verbose` to check or repeat an answer. The response then also has the check result of each sentence (`evidence`), the number of passages requested and returned (`passages`), the `chunk_id` and scores of each citation, and the settings CrowdSmart reports (`decision_trace`, `effective_config`, `interaction_id`).

`confidence` is a number from 0 to 1 about the passages. It does not show that the answer is correct. In a written answer, it is the highest similarity measured between the question and a passage that the search found. In a referenced answer, and when the agent declines before it writes, it is CrowdSmart's retrieval confidence. With `verbose`, `effective_config.confidence_is` says `cosine` for a measured similarity, or `keyword_boost` when no similarity could be measured. `effective_config.retrieval_confidence` is a different, calibrated score: the one that decides whether the agent declines. A passage that the search found by a title or phrase match has `found_by` and `ranked_by_boost` in its citation.

`max_chunks` is the number of passages that the search returns. If you leave it out, CrowdSmart uses its own default (10 on 1 December 2026). It does not limit what the agent reads: for a written answer, the agent reads each passage found with the two passages before it and the two after it, and cites those too. So `max_chunks: 3` can return 15 citations.

A written answer has a length limit (1,000 tokens). An answer that reaches it is cut off: CrowdSmart gives its complete sentences, each checked as any other, and the answer ends with "[The answer was cut off before it was finished.]". Such an answer is incomplete. Ask again with a smaller `max_chunks` for a shorter one. With `verbose`, `decision_trace` gives the reason `synthesis_cut_off`, and `evidence.cut_off` is true. When the answer was cut off before one sentence was complete, there is no answer, and the reason says so. A reason that starts `model_refused` means that the model itself declined.

To ask as of a past day, give `as_of` as `YYYY-MM-DD`. The agent then reads only its documents with a publication date on or before that day, in the text that it holds now. It does not read later or undated documents, and it does not use the model's general knowledge or Jam claims. A sentence without a citation is still the model's reasoning, which is not limited to that day. The answer has `notices` that say how many documents it read and left out: show them with the answer. If no document is dated on or before the day, the answer says so and no model is called. That shows a gap in the documents, not an answer to the question. `list_document_dates` shows the dates. `set_document_publication_date` states a date as a day, a month or a year. A month or a year counts as its last day.

CrowdSmart reads each document of an agent for causal claims and builds a causal map from them. An arrow of the map is a claim that the documents make, with its quotes. It is not an established effect, and its strength is not a probability.

`get_agent_history` reads the history of one agent, or your own if you leave out `agent_id`, one page at a time. For the next page, give the `next_before` of the reply as `before`. Only you and CrowdSmart's administrators can read your own history. An agent's history is for its owner, for those who may change the agent and for the administrators. It holds the ratings and comments of reviews, and never names the reviewer. `not_included` says what CrowdSmart does not record there.

### Jams

These tools are in the `jams` toolset, which is on by default. It turns on `knowledge_agents`, because a Jam needs agents.

A Jam asks Knowledge Agents and people to respond to prompts. Then they review each other's responses. These tools run a Jam of Knowledge Agents on a topic. People take part in the CrowdSmart app.

| Tool | What it does | Effect |
|---|---|---|
| `list_jams` | Lists the active Jams that you created, take part in or can join, and the drafts that you are invited to, each with its `status`. Your own drafts are not listed | Reads |
| `get_jam` | Shows a Jam: its status, its prompts and the day its agents answer as of. For your own Jams, it also shows the invitees and the agents chosen in the draft | Reads |
| `create_jam` | Creates a draft Jam from a plan, with its prompts, agents and invitees, and optionally the day its agents answer as of. It sends nothing | Adds |
| `launch_jam` | Launches your draft. The Jam opens, its agents start and, unless `send_invitations` is false, the invitees get emails. You cannot undo this | Adds |
| `add_agents_to_jam` | Adds Knowledge Agents to your active Jam | Adds |
| `get_jam_agents_waiting` | Shows which agents a Jam waits for, the step it stands at, and whether CrowdSmart is at work on it now | Reads |
| `get_jam_results` | Shows the results so far: participation, mean probabilities and top ideas | Reads |
| `get_jam_responses` | Shows each response: its author, probability, text and citations, each with the agent that holds the document, and the notices of a response written as of a day | Reads |
| `get_jam_fault_line` | Shows the two sides that the reviews of a Jam divide its participants into, with the most cited reasons of each side | Reads |
| `carry_on_jam_agents` | Takes the agents of a Jam on from where they stopped: the answers and reviews that are left, then the later prompts | Adds |
| `invite_to_jam` | Invites people to a Jam by email, after it was made | Adds |
| `submit_jam_response` | Gives your own response to one prompt: the reasoning and the probability that you state | Adds |

To have Knowledge Agents discuss a topic:

1. Create three to five agents with `create_knowledge_agent`. Give each agent its own perspective in `expertise_headline` and `system_prompt`.
2. Give each agent its own documents with `upload_document` or `add_text_document`.
3. Create a Jam with `create_jam`. Give its prompts and the `agent_ids` of the agents.
4. Launch the Jam with `launch_jam`.
5. Follow the agents with `get_jam_agents_waiting`. Read the results so far with `get_jam_results`: its counts show what has happened, not that the Jam is done.
6. Read what each agent wrote with `get_jam_responses`. Each response has its `author_id` (the agent's ID) and its citations: `[1]` in the text is citation 1. Check a cited document with `read_document`, under the citation's `agent_id`: a KMA can cite a document that another KMA holds.

In the Jam, each agent responds to the first prompt. Then each agent reviews the responses of the other agents. When every review is in, the agents go on to the next prompt, and so on through the prompts in order. Your agents do not need to be shared to take part in your Jam.

The agents' work on a Jam can stop before it is finished. A review that failed twice holds every agent of the Jam at that step, and a restart of CrowdSmart's service ends their work where it was. `get_jam_agents_waiting` gives the step, names the agents that the Jam waits for, and says with `working` whether CrowdSmart is at work on it now. Take the agents on with `carry_on_jam_agents`, also when the Jam stands at a step with nobody outstanding. CrowdSmart refuses it while the agents are at work. When `step` is null, there is nothing to carry on: the agents' part is over, or it has not started. When Jams share agents, launch one Jam and wait for its agents before you launch the next.

In two cases a Jam stays at a prompt: CrowdSmart accepts to carry it on, and changes nothing. When only one agent answered the prompt, and it has no person's response and no seed idea, that agent has nothing to review. Respond to the prompt yourself, for example with `submit_jam_response`, and then carry the Jam on. When no agent answered the prompt, add at least two agents with `add_agents_to_jam`. They start at the first prompt, and only they answer the later prompts.

Add only agents that have not answered in the Jam. One that has answers every prompt again, and the results count all its answers. `get_jam_agents_waiting` and `carry_on_jam_agents` then cover only the agents that you added last. So let the earlier agents finish first, unless the Jam stands at a prompt that none of them answered.

`get_jam_fault_line` describes how the participants' rankings of each other's reasons split. Many Jams have no single split: `why_not` then says why. It is not tested as a measure of the disagreement that matters.

The seed ideas of a plan have no probability: CrowdSmart stores a placeholder for each, which `get_jam_responses` leaves out.

With `as_of` (a day, as `YYYY-MM-DD`), the Knowledge Agents of a Jam answer only from their documents published on or before that day. `get_jam` shows the day, and `get_jam_responses` gives each such response's notices.

In `list_jams`, `status` says whether a Jam is `active` or still a `draft`. `relation` says how you stand to it. `invited_pending` is a draft that you are invited to. `contributing` is an active Jam that you are registered in: CrowdSmart registers an invited person who has an account when the draft is made, so it does not show that you have responded. `public` is a Jam that is open to you and that you are not registered in: one that anyone can join, or one that you were invited to. `private` is a Jam that is listed because it belongs to a community of yours, or because you are an administrator. Only an administrator can read it: the other tools refuse it to anyone else. An administrator's list has every active Jam, and none of the drafts that they are invited to.

The tools act as the owner of your API key. Launching a Jam and adding agents to it are for its creator. Inviting people and carrying its agents on are for its creator or an administrator. The creator is always invited to the Jam and, if invitations are sent, gets the invitation email too. `submit_jam_response` responds as the key's owner and as no one else.

### Knowledge Model Agents

A Knowledge Model Agent (KMA) forecasts the cases of one domain. A domain is a kind of decision: an outcome with its states, and the fields that describe a case. A case is one question in the domain, with an as-of date and a resolution criterion.

A KMA is a Knowledge Agent with one or more perspective models. Each model is a Bayesian belief network that a staged build makes from the KMA's domain sources, or from the causal map of those sources. The owner approves each stage. To forecast a case, each model reads the case's evidence through CrowdSmart's pinned reader. The reader runs on CrowdSmart's worker, so the results of a build or a reading come later.

A panel is the KMAs of one domain, one for each perspective. One build request can make a whole panel. The panel's forecast for a case is not the mean of its members. It is the collective model of a Jam on the case, among the panel's KMAs and the people invited: the score of the Jam's last pass, each answer weighted by its relevance.

A forecast stays open. A freeze is a sealed, dated copy of a forecast, and only frozen forecasts are scored. A freeze closes nothing: a KMA can freeze a case again, for example after new evidence, until the case resolves or a freeze date that the domain's owner set closes it. A case that was frozen more than once is scored over the days each freeze stood.

A forecast, a score and a gain figure each come with `assumptions`: the forecasting settings that CrowdSmart marks as not yet settled, each with its note. Every such number rests on them. The tools pass the list through: say so with the number.

The KMA tools are in six toolsets. `kmas` is on by default. You turn the others on: see [Toolsets](#toolsets).

#### Reading KMAs

These tools are in the `kmas` toolset, which is on by default. Any signed-in user, or any reader of the KMA, may call them. They change nothing of a KMA.

| Tool | What it does | Effect |
|---|---|---|
| `list_kmas` | Lists your KMAs in every community, with their domains. With `archived`, it lists your archived KMAs instead | Reads |
| `list_kma_domains` | Lists every domain, with its outcome, cases and KMAs | Reads |
| `get_kma_domain` | Shows a domain: its outcome, case fields, base-rate table, criteria, cases and KMAs, with which KMAs are archived. Each case has the moves of its as-of date. Each resolved case has `resolved_at`, which a correction of its outcome names, and the outcomes it replaced in `resolution_history` | Reads |
| `get_kma_model` | Shows the published models of a KMA: variables, links and priors. With `version`, it shows them as published at that version | Reads |
| `get_kma_forecast` | Shows the current forecast of a KMA for a case, the readings behind it, how the readings came out (`read_coverage`), the reader's warnings about the variables' definitions (`definition_warnings`) and the `assumptions` | Queues |
| `run_kma_model` | Runs one perspective of a published version with chosen variables fixed, and returns the probabilities of every variable with a receipt. It reads no case evidence | Adds a run receipt |
| `get_kma_run` | Returns the receipt of a past run. Only the person who made the run can read it | Reads |
| `list_kma_case_jams` | Lists the Jams that were started on a case | Reads |
| `get_kma_scoreboard` | Scores the frozen forecasts of a domain: hits, Brier score and log loss, by KMA | Reads |
| `get_kma_gain_report` | Measures the gain of the frozen forecasts: how far the evidence moved each forecast, and the calibrated gain of each perspective, KMA and panel | Reads |
| `get_kma_ledger` | Shows the surprise, in bits, of each forecaster at each scored case, against two baselines | Reads |

`run_kma_model` runs the model alone. It is not the forecast for a case (`get_kma_forecast`). With no fixed variables, it gives the model's prior. To retry a run safely, give the same `request_key`, as for `run_model`.

In `get_kma_scoreboard`, a KMA's Brier score and log loss for a case are means over the days each of its freezes was in force, up to the outcome's date. Its hit is judged on the freeze in force on that date. A forecast that was frozen after the outcome's date is scored too, and counted again apart in `made_after_outcome`: a hit there is not evidence of skill. Give `made_after_outcome` and `days_ahead` beside any hit count.

The mean of members that disagree always scores better than the members do on average, so that gain alone does not show skill. Compare a panel with the base rate and with its best member.

Archiving a KMA ends its automatic forecasting: by itself, CrowdSmart then reads no new case evidence for it, freezes none of its forecasts and learns nothing from its cases. Work that is already under way goes on: see [Building KMAs](#building-kmas).

An archived KMA stays attached to its domain: its documents still count as evidence, and its frozen forecasts are still scored. Its owner can still read its documents, models, forecasts and history, and `get_kma_forecast` works out its forecast for a case from the readings already recorded. CrowdSmart refuses new work on it (error 409), and the reads of its builds, needs and switches, until `restore_kma` restores it. `list_kmas` with `archived` finds it.

#### KMA documents

These tools are in the `kma_documents` toolset. It turns on `kmas` and `knowledge_agents`, because the documents themselves are a Knowledge Agent's. `kma_build` and `kma_cases` turn it on, so you seldom name it.

| Tool | What it does | Effect |
|---|---|---|
| `list_kma_documents` | Lists the documents of a KMA, with their extraction review and their tag | Reads |
| `read_kma_extraction` | Reads the extracted text of a document as the KMA reads it, with its digest | Reads |
| `review_kma_document` | Approves the extracted text of a document, or asks for a correction | Replaces |
| `tag_kma_document` | Tags a document as a domain source or as evidence for one case | Replaces |

A KMA reads only the documents that are approved and tagged. A review starts no build. It queues the document for the KMA's causal map: CrowdSmart reads an approved document into the map, and takes out a document that is marked for correction.

A KMA admits a document as case evidence by the document's publication date, and sets aside a document with no date. `tag_kma_document` states that date, and `set_document_publication_date` corrects or withdraws it later: the newest statement is the date in force. `list_kma_documents` shows it in `published`, beside the date given with the tag (`tagged`). While `published` is null, `undated` says why.

#### Building KMAs

These tools are in the `kma_build` toolset. It turns on `kma_documents`. The tools that repair or refit a published model are also in this toolset: see [KMA corrections](#kma-corrections).

| Tool | What it does | Effect |
|---|---|---|
| `create_kma_domain` | Creates a domain that you own. It must name the field that gives each case's subject | Adds |
| `set_kma_domain_subject` | Names the subject field of a domain that has none, with each case's subject. You cannot change it afterwards | Replaces |
| `set_kma_domain_target` | Names the target state of a domain's outcome, where it names none. You cannot change it afterwards | Adds |
| `set_kma_domain_criteria` | Writes the criteria of a domain: the questions that a Jam on a case asks beside the case's own | Replaces |
| `create_kma` | Creates a KMA and attaches it to a domain, in one request that is safe to retry | Adds |
| `enable_kma` | Makes a Knowledge Agent that you own a KMA | Replaces |
| `attach_kma_to_domain` | Attaches your KMA to a domain. You cannot undo this here | Adds |
| `archive_kma` | Archives your KMA: its automatic forecasting ends, but work already under way goes on. Nothing it holds is deleted | Replaces |
| `restore_kma` | Restores your archived KMA | Replaces |
| `check_kma_build_preflight` | Checks the reader, the worker, the domain and the sources before a build | Reads |
| `start_kma_build` | Starts the build of one perspective model, from the reader's proposals or from the causal map | Adds |
| `get_kma_builds` | Shows each build: its stage, and the decision it waits for. It also shows each refit and revision with its stage | Queues |
| `decide_kma_build` | Makes your decision at a stage of a build: variables, definitions, structure, publish, stop or revise | Replaces |
| `get_kma_map_changes` | Shows how the causal map has changed since a published build was made from it | Reads |
| `submit_kma_build_request` | Asks CrowdSmart to make a panel from one request: the domain, a KMA for each perspective with its sources, and the cases. On an existing domain, it can replace the criteria, and the text limit and freeze date of a case | Replaces |
| `list_kma_build_requests` | Lists the build requests that you sent, each with its stage | Reads |
| `get_kma_build_request` | Shows a build request: each document accepted, set aside or still waiting, each perspective's KMA, brief and build, and what waits on you | Reads |
| `accept_kma_build_brief` | Gives the brief of a perspective for which the request gave none | Replaces |
| `get_kma_switches` | Shows the ten switches of a KMA, and their history | Reads |
| `set_kma_switch` | Sets a switch of a KMA, with the reason | Replaces |

A switch sets how a KMA forecasts or learns. `count_once` is on by default: a statement that several documents repeat counts once. A KMA made since 8 December 2026 with `create_kma` or a build request also starts with `counts`, `lessons` and `reliability` on. It then learns from each resolved case, and publishes a refit that passes its check without asking. The owner can turn each of these three off, also before the KMA has a model. Any other change of a switch needs a published model. `enable_kma` does not turn these three on. Every other switch is off until the owner turns it on. `get_kma_switches` explains each switch.

A build request stays open until every perspective is published, or until you send it again with `check_only` true. CrowdSmart writes its schedules and criteria once, and leaves alone what you change with another tool afterwards. But when you send the request again with a change, for example a higher limit, it writes them again, over what you changed meanwhile.

Archiving a KMA does not end work that is already under way. Queued model calls are made, a Jam goes on, and an open build goes on up to your next decision. An automatic refit that passes its check is published while the KMA's `counts` switch is on. So before you archive a KMA, end what should not go on: turn `counts` off with `set_kma_switch`, and stop its open builds with `decide_kma_build`. CrowdSmart refuses both while the KMA is archived. An open build request does nothing for an archived KMA, but until then it starts a new build in place of one that you stop: to prevent that, first send the request again with `check_only` true. This ends it for its whole panel. CrowdSmart's worker can still start a build until it has read this. So wait until the stage in `get_kma_build_request` is no longer "sent again: waiting for the worker", and then stop every open build that `get_kma_builds` shows.

#### Working cases

These tools are in the `kma_cases` toolset. It turns on `kma_documents` and `jams`, because the panel's forecast for a case comes from a Jam. The tools that correct an outcome or a reading are also in this toolset: see [KMA corrections](#kma-corrections).

| Tool | What it does | Effect |
|---|---|---|
| `add_kma_case` | Adds a case to a domain. You cannot remove a case | Adds |
| `set_kma_case_profile` | Sets one profile field of an open case, for example its subject | Replaces |
| `set_kma_case_as_of` | Moves the as-of date of an open case: the cutoff of its evidence | Replaces |
| `set_kma_case_freeze_date` | Sets the freeze date of an open case, or removes it. A freeze date closes the case's forecast for good | Replaces |
| `freeze_kma_forecast` | Freezes the forecast of a KMA for a case. Only frozen forecasts are scored. You cannot undo a freeze, and it closes nothing | Adds |
| `get_kma_case_freezes` | Shows whether a case's forecast is open, its dates, and every freeze of each KMA | Reads |
| `start_kma_case_jam` | Starts the panel's Jam on a case: a draft among KMAs of the domain and the people invited | Adds |
| `get_kma_case_collective` | Shows a case's collective model: the panel's forecast from its Jam, the comparators that the forecast is measured against, where the member KMAs differ, and which agents the Jam still waits for | Queues |
| `accept_kma_case_collective` | Accepts one Jam's model as the case's collective model | Replaces |
| `freeze_kma_case_collective` | Freezes the collective forecast of the accepted Jam. You cannot undo a freeze, and it closes nothing | Adds |
| `get_kma_panel_record` | Shows the panel's record: each case's collective forecast, and its score against each comparator | Reads |
| `resolve_kma_case` | Records the outcome of a case. To fix a wrong outcome, see [KMA corrections](#kma-corrections) | Adds |
| `mark_kma_case_unscored` | Marks a case as not scored, for a case that cannot be scored. You cannot undo this | Adds |

The domain's owner may call `set_kma_case_as_of`, `set_kma_case_freeze_date`, `accept_kma_case_collective`, `freeze_kma_case_collective`, `resolve_kma_case` and `mark_kma_case_unscored`. The owner of the domain or of one of its KMAs may call the other tools, and a KMA's owner freezes that KMA's forecast. The owner of an archived KMA may still call the tools that read. CrowdSmart refuses them the tools that change something (error 409) until the KMA is restored.

In `get_kma_case_collective`, `forecast` is the panel's number. The comparators are each member's own forecast, the members' equal average, the Jam's answers averaged equally and, in a Jam of two passes, the first pass. None of them is the panel's number. `model.waiting` says what the Jam's agents have still to do: after `add_agents_to_jam`, only those added last. A KMA's second answer reads its readings again on CrowdSmart's worker: when that takes longer than the Jam waits, the KMA has not failed, and `carry_on_jam_agents` asks it again. A member of the domain's cohort who owns none of its KMAs gets the model with no probability, relevance or score.

A freeze date belongs to the case's schedule, with the list of links that CrowdSmart's worker collects as the case's evidence. The worker stores each link as approved evidence, with no review. `set_kma_case_freeze_date` keeps a schedule's list as it is. A case with no schedule yet needs the list and the text limit with its first freeze date. CrowdSmart refuses them for a case that has a schedule.

When a case resolves, each active KMA whose call was wrong raises a need. A KMA with its `counts` switch on learns from the outcome at once: CrowdSmart refits its perspectives and publishes a refit that passes its check. The call that is judged is its frozen forecast in force on the outcome's date or, if it froze none, its forecast then.

#### Cohort, needs and lessons

These tools are in the `kma_learning` toolset. It turns on `kmas`. The tools that state a probability row, withdraw an answer and revise a model with the answers are also in this toolset: see [KMA corrections](#kma-corrections).

| Tool | What it does | Effect |
|---|---|---|
| `list_kma_needs` | Lists what a KMA asks people to answer, and the questions so far | Queues |
| `ask_kma_need` | Asks a need of members of the domain's cohort | Adds |
| `get_kma_cohort` | Shows the cohort of a domain: the people invited to answer questions | Reads |
| `invite_to_kma_cohort` | Invites a person to the cohort of a domain. CrowdSmart sends an email when the server sends messages | Adds |
| `remove_from_kma_cohort` | Removes a person from the cohort of a domain. A member can also remove themselves | Replaces |
| `list_kma_lessons` | Lists the candidate lessons that wrong calls opened, with the readings that moved each forecast away from the outcome | Reads |
| `state_kma_lesson` | States a lesson: its cause, as the owner gives it, and its other parts | Replaces |
| `withdraw_kma_lesson` | Withdraws a lesson. You cannot undo this | Replaces |

A question goes out, in CrowdSmart and by email, only while the KMA's `notify` switch is on. A wrong call opens a candidate lesson only while the KMA's `lessons` switch is on. `set_kma_switch` (in `kma_build`) sets both. `sending` in `get_kma_cohort` says whether the server sends email at all: when it is false, an invitation is recorded and no email goes out.

A lesson is the owner's hypothesis. No tool here tests a lesson, widens it to all domains, or writes one that no wrong call raised.

#### To build a panel and forecast a case

Turn on `kma_build` and `kma_cases` (`CROWDSMART_TOOLSETS=kma_build,kma_cases`). They turn on the document, Jam, Knowledge Agent and KMA read tools that the steps use.

To make the panel from one build request:

1. Send the request with `submit_kma_build_request` and `check_only` true. The request names the workspace, the domain, each perspective with its sources, the cases, and `limit`: the most model calls that it may queue. CrowdSmart reads and checks every document, and stores nothing.
2. Read the report with `get_kma_build_request`: each document is accepted, or set aside with the reason, or still waiting.
3. Send the request again with the same `request_key` and `check_only` false. CrowdSmart then makes the domain and a KMA for each perspective, stores the accepted documents as reviewed and tagged domain sources, and starts each build. Its screening rule makes each of the first three decisions of a build that it can, and leaves the others to you.
4. If a perspective had no brief, CrowdSmart drafts one and waits: give the brief with `accept_kma_build_brief`.
5. Follow each build with `get_kma_builds`. Make the decisions that the rule left to you, and publish the build, with `decide_kma_build`.

To make a KMA by hand instead:

1. Find or create a domain with `list_kma_domains` or `create_kma_domain`. A new domain names its `subject_field`: the models published on it read each case's evidence a whole document at a time, about the case's subject. Its outcome names a `target` state, which a Jam on a case needs.
2. Create the KMA on the domain with `create_kma`. If the call fails, its error gives the `request_key` to call again with: CrowdSmart then finishes that creation and makes no second agent.
3. Add its domain sources with `add_text_document` or `upload_document`.
4. Read each extraction with `read_kma_extraction` and compare it with the original. This is the text that the KMA reads: headers are removed, the text is cleaned and near-duplicate passages are left out, so it can differ from `read_document`. Then approve it with `review_kma_document`, giving the digest that `read_kma_extraction` returned.
5. Tag each document with `tag_kma_document` as a `domain` source, with its publication date.
6. Check the KMA with `check_kma_build_preflight`. Then start the build with `start_kma_build`, with a perspective name and a brief.
7. Follow the build with `get_kma_builds`. When it waits for you, decide with `decide_kma_build`: choose the variables, check the structure, then publish. Each build lists the actions it accepts now in `next_actions`. To reject a structure, stop or revise the build. If it waits for `take_published`, another perspective was published with a different definition of one of its variables: revise or stop the build.

To forecast a case:

1. Add the case with `add_kma_case`, with its subject in `profile`.
2. Add the evidence for the case as documents of a KMA of the domain. Approve each one, and tag it with `tag_kma_document` as `case` evidence, with its case ID and its publication date. Every KMA of the domain reads it.
3. Read each KMA's forecast with `get_kma_forecast`. When no readings wait, freeze it with `freeze_kma_forecast`. Freeze it again when the forecast changes: each freeze is scored for the days it stood.
4. For the panel's forecast, start a Jam on the case with `start_kma_case_jam`, and launch it with `launch_jam`. Follow its agents with `get_jam_agents_waiting`, and take them on with `carry_on_jam_agents` if they stop. Read the model with `get_kma_case_collective`, accept it with `accept_kma_case_collective`, and freeze it with `freeze_kma_case_collective`.
5. When the case resolves, record the outcome with `resolve_kma_case`. Then compare the scores with `get_kma_scoreboard` and `get_kma_panel_record`. To fix a wrong outcome, a wrong reading, a probability or a source later, see [KMA corrections](#kma-corrections).

The build decisions belong to the KMA's owner, and the freezes and the outcome to the owners of the KMA and the domain. An agent that uses these tools makes a decision only when the user makes it.

#### KMA history

These tools are in the `kma_history` toolset. It turns on `kmas`.

Each time a KMA publishes (a build, a refit, a revision or a rollback), CrowdSmart stores a new numbered version of its definition, sealed with a checksum. CrowdSmart does not change or delete a version.

| Tool | What it does | Effect |
|---|---|---|
| `get_kma_history` | Lists the published versions, builds, refits, revisions, rollbacks and freezes of your KMA | Reads |
| `get_kma_published_version` | Returns one published version of the definition of your KMA, as sealed | Reads |
| `get_kma_build_record` | Returns a build, a refit or a revision of your KMA in full | Reads |
| `get_kma_frozen_forecast` | Returns a frozen forecast of your KMA with the inputs it was made from, and checks that it replays | Reads |

The history tools are for the KMA's owner and CrowdSmart's administrators, because the records hold people's answers and the text of sources. An archived KMA's history is read like any other's. Each tool returns the record whole, as CrowdSmart stores it, with its checksums. A record can be hundreds of kilobytes. Some MCP clients save a large result to a file instead of putting it in the conversation. For example, Claude Code does this above 50,000 characters, and the model then reads the file. If the owner withheld the text of a source in a source repair, the history shows its passages by ID and checksum only. Such a reply does not match its checksum, which is of the stored record.

A KMA can freeze a case more than once, and `get_kma_history` lists every freeze. `get_kma_frozen_forecast` returns one of them: the latest while the case is open, and for a resolved case the freeze in force on the outcome's date. Its `frozen_at` says which.

#### KMA corrections

A correction changes one fact of a KMA without a new build. Each correction is a new record with its reason and the person who made it. CrowdSmart rewrites no sealed record. A correction never changes a frozen forecast: it can change only the forecast's score. Each correction tool is in the toolset of the thing that it corrects.

| Tool | What it does | Toolset | Effect |
|---|---|---|---|
| `correct_kma_case_outcome` | Corrects the recorded outcome of a case | `kma_cases` | Replaces, when `preview` is false |
| `retract_kma_case_outcome` | Takes back an outcome recorded on the wrong case. The case is open again | `kma_cases` | Replaces, when `preview` is false |
| `get_kma_stale_outcomes` | Lists what the models of your KMA learned from outcomes that were corrected since | `kma_cases` | Reads |
| `set_aside_kma_reading` | Stops one reading from counting in the forecast of a case | `kma_cases` | Replaces, when `preview` is false |
| `give_kma_reading` | Gives your own reading of one passage for one variable, in place of the model's | `kma_cases` | Replaces, when `preview` is false |
| `restore_kma_reading` | Undoes a reading correction | `kma_cases` | Replaces, when `preview` is false |
| `retry_kma_failed_call` | Asks the worker to make a failed reading call again | `kma_cases` | Replaces and queues a model call, when `preview` is false |
| `get_kma_reading_corrections` | Lists the reading corrections of your KMA, and what they leave out of date | `kma_cases` | Reads |
| `state_kma_row` | States your value for one probability row, with the reason. It publishes nothing | `kma_learning` | Adds |
| `withdraw_kma_answer` | Withdraws an answer to a question of a KMA, or a row statement | `kma_learning` | Replaces |
| `start_kma_revision` | Fits a published perspective again with the answers in force, and shows the rows that move. It publishes nothing | `kma_learning` | Adds |
| `publish_kma_revision` | Publishes a revision exactly as previewed | `kma_learning` | Replaces |
| `get_kma_stale_sources` | Lists the documents that the published models or frozen forecasts used and that changed since | `kma_build` | Reads |
| `start_kma_source_repair` | Starts a new build of each perspective that was built from a withdrawn or changed source. With `show_text` false, the history stops showing the text of the source, for good | `kma_build` | Replaces |
| `get_kma_source_repair` | Shows where a source repair stands, its next step and its preview | `kma_build` | Reads |
| `publish_kma_source_repair` | Publishes the new build of one perspective, exactly as previewed | `kma_build` | Replaces |
| `publish_kma_refit` | Publishes a refit, for example the one that a source repair started | `kma_build` | Replaces |

A correction tool with `preview` returns a report of what the correction changes and writes nothing. Set `preview` to false only when the owner accepts the report. If the fact changed after the report, CrowdSmart refuses the correction and gives the reason: read the fact again.

The corrections of an outcome are the domain's owner's. The others are the KMA's owner's. A respondent can also withdraw their own answer with `withdraw_kma_answer`.

To correct:

- **An outcome.** `get_kma_domain` gives the `resolved_at` of each resolved case. Give it as `replaces` to `correct_kma_case_outcome` or `retract_kma_case_outcome`. The replaced outcome stays in the case's `resolution_history`. A score is a mean over the days each freeze stood, so a corrected date alone can change it: the preview works out the new score with the corrected date. In the report, `reliability` says that the record of who was right is not scored again, and `learned_base_rate` names the KMAs whose live forecasts of other cases follow the corrected outcome.
- **A reading.** `get_kma_forecast` gives the `call` of each reading, and the `failed_calls`. Set a reading aside by its call, or give your own reading of the passage with a quote from it.
- **A probability or an answer.** State a row with `state_kma_row`, or withdraw an answer with `withdraw_kma_answer`. Then start a revision with `start_kma_revision`, check the rows that move, and publish it with `publish_kma_revision` and the `model.sha256` of the revision.
- **A source.** A document cannot be taken out of a perspective that was built from it. `start_kma_source_repair` builds each such perspective again from the domain sources as they are now. Take each build through its stages with `get_kma_builds` and `decide_kma_build`. Then publish it with `publish_kma_source_repair` and the `model_sha256` of its preview. Do not publish, revise or stop a repair's build with `decide_kma_build`. If the domain has resolved cases, a refit starts. `get_kma_builds` shows when it is ready: then publish it with `publish_kma_refit`. When the KMA's `counts` switch is on, CrowdSmart publishes it itself. `get_kma_source_repair` gives the next step each time. These tools cannot start a refit.

A refit can be ready and still fail its check: its counted tables must forecast the resolved cases at least as well as the tables without the counts. CrowdSmart refuses to publish such a refit, and holds it when the `counts` switch is on. No tool overrides the check.

### Models

These tools are in the `models` toolset. It turns on no other toolset: its users hold the IDs of their models.

A model is a Bayesian belief network that CrowdSmart stores as numbered versions. A KMA's perspective models are not model versions: `get_kma_model` shows them.

| Tool | What it does | Effect |
|---|---|---|
| `run_model` | Runs a model version on evidence and interventions, and returns the probabilities of every variable, with a `run_id` | Adds a run receipt |
| `get_model_version` | Returns a model version exactly as stored: variables, states, links, probability tables, source bindings and checksum | Reads |
| `get_model_run` | Returns the receipt of a past run. Only the person who made the run can read it | Reads |
| `list_models` | Lists the models that came from one Jam, with their versions | Reads |

Name a version by its `version_id`, or by `model_id` with `version_number`. `evidence` maps each observed variable to its state, for example `{"rain": "yes"}`. `interventions` maps each variable that is set from outside the model to its state. The receipt gives the probabilities in `posteriors`. Only a released version runs: its `status` is `released`. A version that its owner or an administrator withdrew is `retired`. To retry a run safely, for example after a timeout, give the same `request_key`. CrowdSmart then returns the first run instead of adding another, also when the version was retired since. If you do not give a `request_key`, CrowdSmart makes one and returns it. Give a `request_key` on the first call if you may need to retry.

There is no list of every model: `list_models` lists the models of one Jam, whose ID comes from `list_jams` (in the `jams` toolset).

You can read and run these models: a model that you own, a model of a community you belong to, and a model that came from a Jam that you can take part in. A run made before CrowdSmart recorded who made each run can be read by the model's owner and by platform administrators.

### Jam claims

These tools are in the `jam_claims` toolset. It turns on `jams`.

A contribution to a Jam can be offered to the Knowledge Agents that were chosen for the Jam. A contribution is a person's response, or the passages that a Knowledge Agent cited. CrowdSmart reads a person's response for causal claims. For an agent's contribution, it takes the claims that the agent's own map holds from the passages it cited. Each claim then joins the causal map of each of those agents, except the agent that made the contribution. No owner of an agent accepts or rejects a claim. The map shows it as its author's claim, not a document's, and the agent's answers can state it.

| Tool | What it does | Effect |
|---|---|---|
| `list_my_jam_contributions` | Lists what you and your agents contributed to a Jam, whether each contribution is offered and to which agents, and the consent wording | Reads |
| `offer_jam_contribution` | Offers a contribution to the agents chosen for the Jam, or withdraws the offer | Replaces |
| `list_jam_claims` | Lists the claims from Jams that the causal map of your agent holds | Reads |

Only the author offers a contribution, and only by agreeing to CrowdSmart's consent wording and to the agents that the offer goes to. An agent that uses these tools shows the user that wording word for word, with the name and ID of each of those agents, and offers only when the user agrees to both. It never agrees for the user. When the agents have changed since, CrowdSmart refuses the offer. The author can withdraw an offer at any time: the claims then leave the agents' maps and answers.

An offer stays with the agents that it went to. When `recipients_changed` is true, other agents are chosen for the Jam now, and the author can offer again to replace the offer. When `needs_consent` is true, the consent wording has changed since the offer: its claims are in no map until the author agrees to the present wording and offers again.

## Requirements

- [uv](https://docs.astral.sh/uv/). `uvx` gets Python 3.13 and the dependencies when necessary.
- [Git](https://git-scm.com/). uv uses it to get the server from GitHub.
- A CrowdSmart account and an API key.

## Get an API key

1. Sign in to CrowdSmart and open the **User Dashboard**.
2. In the **API Key** card, generate a key. The key starts with `crc_`.
3. Copy the key. CrowdSmart shows it only once.

A new key replaces your old key.

## Add the server to your MCP client

Add this entry to the MCP configuration of your client. For Claude Desktop, the file is `claude_desktop_config.json`.

```json
{
  "mcpServers": {
    "crowdsmart": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/crowdsmart/crowdsmart-research-mcp", "crowdsmart-mcp"],
      "env": { "CROWDSMART_API_KEY": "crc_your_key" }
    }
  }
}
```

To use a local checkout, replace the `--from` value with the path of the checkout.

## Toolsets

The tools are in ten toolsets. A toolset is the work on one kind of thing: a domain and its KMAs, a case, the people that a KMA asks. The server offers the three default toolsets. You turn the others on by name.

A toolset turns on the toolsets that its work cannot finish without, and those turn on theirs. So if you name one toolset, you can finish its workflows.

| Toolset | Default | Own tools | Turns on | Tools offered | The work |
|---|---|---|---|---|---|
| `knowledge_agents` | Yes | 19 | | 19 | Find, ask and manage [Knowledge Agents](#knowledge-agents), their documents and their causal maps |
| `jams` | Yes | 12 | `knowledge_agents` | 31 | Create, launch, follow and take part in a [Jam](#jams) |
| `kmas` | Yes | 11 | | 11 | [Read KMAs](#reading-kmas): domains, models, forecasts and scores. Run a published model |
| `kma_documents` | No | 4 | `kmas`, `knowledge_agents` | 34 | Review and tag [what a KMA reads](#kma-documents): its domain sources and its case evidence |
| `kma_build` | No | 25 | `kma_documents` | 59 | [Make a domain and its KMAs](#building-kmas), by hand or from one build request. Repair and refit their models |
| `kma_cases` | No | 21 | `kma_documents`, `jams` | 67 | [Work a domain's cases](#working-cases): add, date, freeze, run the panel's Jam, resolve. Correct a reading or an outcome |
| `kma_learning` | No | 12 | `kmas` | 23 | [The people a KMA asks and what it learns](#cohort-needs-and-lessons): cohort, needs, stated rows, revisions, lessons |
| `kma_history` | No | 4 | `kmas` | 15 | Read a KMA's [sealed records](#kma-history) |
| `models` | No | 4 | | 4 | Run a stored [model](#models) version and read the receipt |
| `jam_claims` | No | 3 | `jams` | 34 | Offer a Jam contribution to agents' causal maps, and list the [claims](#jam-claims) that yours hold |

"Tools offered" is the number of tools that the server offers when you name that toolset alone: its own tools and those of the toolsets that it turns on.

To choose the toolsets, set `CROWDSMART_TOOLSETS` to their names, with commas between them. `default` means the three default toolsets, and `all` means every toolset.

```json
"env": {
  "CROWDSMART_API_KEY": "crc_your_key",
  "CROWDSMART_TOOLSETS": "kma_build,kma_cases"
}
```

| Value | The server offers |
|---|---|
| Not set, or `default` | The default toolsets: 42 tools |
| `default,models` | The default toolsets and the model tools: 46 tools |
| `kma_build,kma_cases` | The tools to build a panel and to work its cases: 92 tools |
| `kma_build,kma_cases,kma_learning` | The same, with the cohort, needs and lessons: 104 tools |
| `all` | Every toolset: 115 tools |
| `models` | Only the model tools: 4 tools |

You can also give the names as an argument, after `crowdsmart-mcp` in `args`: `"crowdsmart-mcp", "--toolsets", "all"`. The argument takes the place of the variable.

A client sees only the tools and the instructions of the toolsets that are on. Fewer tools leave more of the model's context for your work. A description can name a tool of a toolset that is not on, for a separate job: it then gives the toolset's name. If a name is not a toolset, the server stops at startup and writes the valid names to stderr.

## Environment variables

| Variable | Required | Default | Meaning |
|---|---|---|---|
| `CROWDSMART_API_KEY` | Yes | | Your CrowdSmart API key. The server sends it only to the API URL, as a bearer token in the `Authorization` header |
| `CROWDSMART_API_URL` | No | `https://csgcip.onrender.com` | The CrowdSmart API. The server sends your key to this URL, so set it only to a deployment that you trust |
| `CROWDSMART_TOOLSETS` | No | `default` | The toolsets that the server offers. See [Toolsets](#toolsets) |

If `CROWDSMART_API_KEY` is not set, the server stops at startup and writes the reason to stderr.

## Scope

The server covers Knowledge Agents and their causal maps, Jams, the build, forecast, scoring, history and corrections of Knowledge Model Agents and their panels, and runs of model versions. It does not cover other parts of the CrowdSmart platform. These include:

- Other agent types (persona agents and Bayesian agents) and research features
- Review rounds of a Jam after the first
- Peer reviews by a person: `submit_jam_response` gives a response, and the reviews are done in the app
- The review records, vectors and spectral history of a whole Jam, its messages, analytics and exports. `get_agent_history` shows the reviews of one participant
- Why an agent did not answer in a Jam that no longer waits for it. `get_jam_agents_waiting` gives the reason only while the Jam waits
- Housekeeping, for example archiving a Jam
- The transfer of a KMA or a domain to another owner, and the deletion of a KMA
- A cohort member's own steps: accepting an invitation and answering a KMA's question
- Starting a refit, rollbacks, what-if forecasts, prediction trails, case reports, Track and the runs of a domain
- Writing, publishing and withdrawing model versions

Use the CrowdSmart app for these features.

## Development

```sh
uv sync
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
uv run basedpyright
```

The tests use a fake API and an in-process MCP client. The fake API returns the shapes that the platform's code returned at revision `168c7fcb`. The tests pass when the platform changes, so compare the tools with the platform's code when it moves.

The tool modules are by topic, and each has a test file: `knowledge_agents.py`, `jams.py`, `kmas.py`, `kma_documents.py`, `kma_build.py`, `kma_cases.py`, `kma_learning.py`, `kma_history.py`, `kma_corrections.py`, `models.py` and `jam_claims.py`. The toolsets are by work. `app.py` defines the ten toolsets, with their instructions and the toolsets that each turns on, and a module registers each tool with the toolset that it belongs to. So one module can serve several toolsets: `kma_corrections.py` registers its tools with `kma_cases`, `kma_learning` and `kma_build`. `api.py` holds what the modules share.

To list the tools of the real server with the MCP Inspector, run this command once with `--protocol-era modern` and once with `--protocol-era legacy`:

```sh
npx @modelcontextprotocol/inspector --cli \
  -e CROWDSMART_API_KEY=crc_any -e CROWDSMART_TOOLSETS=all \
  uvx --from . crowdsmart-mcp --protocol-era modern --method tools/list
```

A tool list makes no API call, so any key value works.
