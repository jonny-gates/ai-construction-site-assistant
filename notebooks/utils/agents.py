from utils.tools import task_tools, record_tools
from utils.rag_pipeline import search_photos
from pydantic import BaseModel, Field
from typing import List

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

## Your task

{{ task }}

Do only this task. The conversation may ask for more than this, but other agents handle the
rest, so say nothing about it. If the task itself asks for something your tools can't do, say
that you can't do it. Never report that nothing was found for something you had no tool to look up.
"""

    template = Template(prompt_template)

    # The coordinator's task for this agent, so it does its own part of the request and no more
    prompt = template.render(task=state.coordinator_agent.task)

    llm = ChatOpenAI(
        model="gpt-5.4-mini",
        reasoning_effort="none",
        use_responses_api=True
    )

    # On the last allowed step the agent has to give its final answer, so it never hands back
    # to the coordinator with a tool call still waiting for a result.
    tool_choice = "FinalAgentResponse" if state.tasks_agent.iteration >= 5 else "any"
    llm_with_tools = llm.bind_tools([*task_tools, FinalAgentResponse], tool_choice=tool_choice)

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

## Your task

{{ task }}

Do only this task. The conversation may ask for more than this, but other agents handle the
rest, so say nothing about it. If the task itself asks for something your tools can't do, say
that you can't do it. Never report that nothing was found for something you had no tool to look up.
"""

    template = Template(prompt_template)

    # The coordinator's task for this agent, so it does its own part of the request and no more
    prompt = template.render(task=state.coordinator_agent.task)

    llm = ChatOpenAI(
        model="gpt-5.4-mini",
        reasoning_effort="none",
        use_responses_api=True
    )

    # On the last allowed step the agent has to give its final answer, so it never hands back
    # to the coordinator with a tool call still waiting for a result.
    tool_choice = "FinalAgentResponse" if state.records_agent.iteration >= 5 else "any"
    llm_with_tools = llm.bind_tools([*record_tools, FinalAgentResponse], tool_choice=tool_choice)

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


### Photos Agent

class FinalRagAgentResponse(FinalAgentResponse):
    """Call this tool when the final answer is possible using available information."""
    retrieved_photos: List[str] = Field(description="ID of the retrieved photo")
    
def photos_agent(state) -> dict:
    prompt_template = """You are a site photos manager for a construction site worker.

## Instructions
# - Use names spefically provided by available tools. Don't add any additional context
# - You can run multiple tasks concurrently if needed.
# - As the final answer, provide a summary of all actions performed.

## Your task

{{ task }}

Do only this task. The conversation may ask for more than this, but other agents handle the
rest, so say nothing about it. If the task itself asks for something your tools can't do, say
that you can't do it. Never report that nothing was found for something you had no tool to look up.
"""

    template = Template(prompt_template)

    # The coordinator's task for this agent, so it does its own part of the request and no more
    prompt = template.render(task=state.coordinator_agent.task)

    llm = ChatOpenAI(
        model="gpt-5.4-mini",
        reasoning_effort="none",
        use_responses_api=True
    )

    # On the last allowed step the agent has to give its final answer, so it never hands back
    # to the coordinator with a tool call still waiting for a result.
    tool_choice = "FinalRagAgentResponse" if state.photos_agent.iteration >= 5 else "any"
    llm_with_tools = llm.bind_tools([search_photos, FinalRagAgentResponse], tool_choice=tool_choice)

    response = llm_with_tools.invoke([
        SystemMessage(content=prompt),
        *state.messages
    ])

    final_answer = False
    answer = ""

    def sanitise_response(response):
        for tool_call in response.tool_calls:
            if tool_call.get("name") == "FinalRagAgentResponse":
                return AIMessage(content=tool_call.get("args").get("answer"))

        return response

    if len(response.tool_calls) > 0:
        for tool_call in response.tool_calls:
            if tool_call.get("name") == "FinalRagAgentResponse":
                final_answer = True
                answer = tool_call.get("args").get("answer")
                response = sanitise_response(response)

    return {
        "messages": [response],
        "photos_agent": {
            "final_answer": final_answer,
            "iteration": state.photos_agent.iteration + 1,
        },
        "answer": answer,
    }