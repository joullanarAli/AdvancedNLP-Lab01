# Lab02 State-storage research — reviewed revision

Review provenance: assistant-assisted offline revision of the original model-generated candidate; human approval pending. Based only on the five saved evidence records and durable queue. No new harness research was performed.

## Evidence-backed approaches

- **MemGPT:** The secondary Emergent Mind overview describes OS-inspired virtual context management, hierarchical memory tiers, paging, summarization and semantic indexing. These mechanisms aim to extend effective context; the saved evidence does not establish measured cost or performance improvements [E1].
- **A-MEM:** The research paper describes dynamic memory structuring inspired by Zettelkasten, using atomic notes and flexible links instead of predetermined memory operations. The stored quotation starts mid-word; the remaining passage supports this description, but its opening boundary is incomplete [E2].
- **LangGraph:** Checkpointers save graph state at each super-step, grouped by thread, supporting human-in-the-loop workflows, memory, time travel and fault tolerance. This evidence establishes thread-scoped checkpoint persistence, not a separate cross-thread long-term memory store [E3].
- **OpenAI Agents:** The documentation distinguishes application-managed conversation history, SDK-managed sessions and server-managed continuation using stored IDs. Interrupted approval flows expose pending decisions and a serializable state snapshot for later continuation. The evidence does not establish exactly-once external effects [E4].
- **Temporal:** The documentation describes preserving operation state and progress and resuming after failures. The saved quotation supports durable execution but does not establish event-history replay details or exactly-once effects [E5].

## Comparison and limitations

Memory architectures (MemGPT and A-MEM) address organization and retrieval of information. LangGraph addresses graph execution checkpoints; OpenAI Agents addresses conversation continuity and interrupted approval flows; Temporal addresses durable operation progress. These are complementary rather than interchangeable approaches. As analytical interpretations, memory architectures may require additional retrieval policies, framework-specific state may require adaptation when migrating, and durable execution infrastructure may introduce operational overhead. These trade-offs were not empirically measured in the saved sources. Artifact storage as a distinct mechanism, cross-thread memory guarantees, latency, costs and comparative performance remain insufficiently researched.

## Coverage and omissions

The frozen queue contains 44 discovered URLs: 6 successfully fetched, 1 failed, 1 skipped and 36 pending. Five fetched sources contributed evidence. The sixth fetch was an A-MEM PDF; its content did not contribute verified readable evidence, and the HTML version was used instead. The LangGraph documentation fetch failed with a connection error; an official repository page supplied evidence instead. A secondary LangMem article was skipped; the remaining pending URLs were not read because the five-source synthesis threshold was reached. Coverage is limited to this queue, not the entire web. The five-source criterion is met, but not every requested subtopic was fully resolved.

## Discovery queries
- LangGraph checkpointing persistence state documentation
- LLM agent memory architecture MemGPT paper
- agent state recovery interruption checkpointing OpenAI Anthropic
- A-MEM agentic memory LLM agents arxiv abstract
- LangGraph persistence checkpointing threads docs
- Durable Execution Temporal durable workflow state recovery agent
- OpenAI Agents SDK handoff session state persistence documentation
- LangMem long-term memory semantic episodic procedural documentation
- LangMem long-term memory semantic episodic procedural memory LLM agents documentation
- Temporal durable execution workflow state recovery documentation

## Evidence bibliography

[E1] https://www.emergentmind.com/topics/memgpt
[E2] https://arxiv.org/html/2502.12110v11
[E3] https://github.com/langchain-ai/langgraphjs/blob/main/docs/docs/concepts/persistence.md
[E4] https://platform.openai.com/docs/guides/agents/results
[E5] https://docs.temporal.io/durable-execution
