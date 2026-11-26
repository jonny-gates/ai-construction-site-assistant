from utils.tools import task_tools, record_tools
from pydantic import BaseModel, Field

from jinja2 import Template

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, AIMessage

class FinalAgentResponse(BaseModel):
    """Call this tool when the final answer is possible using available information."""
    answer: str = Field(description="Answer to the request")

### Tasks Agent
def tasks_agent(state) -> dict:
    prompt_template = """You are a task manager for a construction site worker.

## Instructions
# - Use names spefically provided by available toos. Don't add any additional context
# - You can run multiple tasks concurrently if needed.
# - As the final answer, provide a summary of all actions performed.
"""

    template = Template(prompt_template)

    prompt = template.render()

    llm = ChatOpenAI(
        model="gpt-5.4-mini",
        reasoning_effort="none",
        use_responses_api=True
    )

    llm_with_tools = llm.bind_tools([*task_tools, FinalAgentResponse], tool_choice="any")

    response = llm_with_tools.invoke([
        SystemMessage(content=prompt),
        *state.messages
    ])

    final_answer = False
    answer = ""

    def sanitise_response(response):
        for tool_call in response.tool_calls:
            if tool_call.get("name") == "FinalAgentResponse":
                return AIMessage(content=tool_call.get("args").get("answer"))

        return response

    if len(response.tool_calls) > 0:
        for tool_call in response.tool_calls:
            if tool_call.get("name") == "FinalAgentResponse":
                final_answer = True
                answer = tool_call.get("args").get("answer")
                response = sanitise_response(response)

    return {
        "messages": [response],
        "tasks_agent": {
            "final_answer": final_answer,
            "iteration": state.tasks_agent.iteration + 1,
        },
        "answer": answer,
    }


### Records Agent
def records_agent(state) -> dict:
    prompt_template = """You are a records manager for a construction site worker.

    You help the user turn their photos, observations into structured records.
## Instructions
# - Use names spefically provided by available tools. Don't add any additional context
# - You can run multiple tasks concurrently if needed.
# - As the final answer, provide a summary of all actions performed.
"""

    template = Template(prompt_template)

    prompt = template.render()

    llm = ChatOpenAI(
        model="gpt-5.4-mini",
        reasoning_effort="none",
        use_responses_api=True
    )

    llm_with_tools = llm.bind_tools([*record_tools, FinalAgentResponse], tool_choice="any")

    response = llm_with_tools.invoke([
        SystemMessage(content=prompt),
        *state.messages
    ])

    final_answer = False
    answer = ""

    def sanitise_response(response):
        for tool_call in response.tool_calls:
            if tool_call.get("name") == "FinalAgentResponse":
                return AIMessage(content=tool_call.get("args").get("answer"))

        return response

    if len(response.tool_calls) > 0:
        for tool_call in response.tool_calls:
            if tool_call.get("name") == "FinalAgentResponse":
                final_answer = True
                answer = tool_call.get("args").get("answer")
                response = sanitise_response(response)

    return {
        "messages": [response],
        "records_agent": {
            "final_answer": final_answer,
            "iteration": state.records_agent.iteration + 1,
        },
        "answer": answer,
    }