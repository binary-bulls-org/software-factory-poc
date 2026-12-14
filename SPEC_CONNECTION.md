# Spec Planner to Plan and Test Connection

## Goal
Connect the spec planner agent's output to the implementation planner and test writer agents, enabling a seamless workflow from issue specification to implemented tests.

## Background
The repository uses a multi-agent workflow:
1. **Spec planner** (step 0): Conversation-based specification from an issue
2. **Implementation planner**: Writes an implementation plan from the spec
3. **Test writer**: Writes tests from the implementation plan
4. **Developer**: Implements code from the tests

## Current Workflow
- Spec planner runs via `on_spec_conversation.yml` when `spec` label is added
- After spec approval, maintainer adds `agent-ready` label
- `on_issue_labeled.yml` triggers the developer agent
- Developer implements and opens a draft PR labeled `ready-for-review`

## Connection Points
The following connections need to be established:

### 1. Spec Output → Implementation Plan
The spec planner's final specification (stored in the issue) should be automatically available to the implementation planner when it runs. Currently, the implementation planner reads the issue text directly.

**Change needed:** Add a mechanism for the implementation planner to access the spec that was defined in the conversation phase.

### 2. Implementation Plan → Test Writer
The implementation plan (posted as `## Implementation plan` comment) should be automatically picked up by the test writer agent.

**Change needed:** The test writer workflow (`agent_plan_and_tests.yml` or `agent_test_writer.yml`) should automatically detect and use the implementation plan from the issue.

### 3. Test Coverage ↔ Spec Acceptance Criteria
Tests written from the implementation plan should reference back to the spec planner's acceptance criteria, ensuring full traceability.

**Change needed:** Tests should include references to the original spec acceptance criteria.

## Proposed Implementation

### Phase 1: Documentation
- Document the expected data flow between agents
- Define the interface between spec planner output and implementation planner input
- Establish the format for implementation plans posted on issues

### Phase 2: Workflow Integration
- Modify the `agent_plan_and_tests.yml` workflow to automatically detect the spec phase completion
- Add a connector script that transfers spec data between agents

### Phase 3: Test Traceability
- Ensure tests reference spec acceptance criteria
- Add a verification step that checks test coverage against spec goals

## Acceptance Criteria
- [ ] Spec planner output is accessible to implementation planner
- [ ] Implementation plan is automatically picked up by test writer
- [ ] Tests reference original spec acceptance criteria
- [ ] End-to-end flow from issue to implemented tests works without manual intervention

## Out of Scope
- Changing existing workflow YAML files (`.github/`)
- Modifying system prompts (`.software_factory/`)
- Adding new agent types or changing agent behaviors

## Constraints
- Cannot edit `.github/` or `.software_factory/` directories
- Must work within the existing Hermes/Claude agent framework
- Changes must be compatible with the existing Docker-based deployment

## Open Questions
- What is the best mechanism for passing spec data between agents without modifying workflow files?
- How should tests reference back to spec acceptance criteria?
- What is the minimal set of changes needed to establish the connection?