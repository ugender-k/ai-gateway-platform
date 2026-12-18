from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Feedback(Input):
    request_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    rating: int = Field(ge=-1, le=1)


class Message(Input):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class Chat(Input):
    model: str = Field(min_length=1, max_length=256, pattern=r"^\S+$")
    messages: list[Message] = Field(min_length=1, max_length=256)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int = Field(default=256, ge=1, le=4096)
    stream: StrictBool = False


class Assistant(BaseModel):
    role: Literal["assistant"]
    content: str


class Choice(BaseModel):
    index: Literal[0]
    message: Assistant
    finish_reason: Literal["stop", "length", "content_filter"]


class Usage(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class Completion(BaseModel):
    id: str = Field(min_length=1)
    object: Literal["chat.completion"]
    created: int = Field(ge=0)
    model: str
    choices: list[Choice] = Field(min_length=1, max_length=1)
    usage: Usage | None = None


class Failure(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code
        super().__init__(code)


class Delta(BaseModel):
    role: Literal["assistant"] | None = None
    content: str | None = None


class StreamChoice(BaseModel):
    index: Literal[0]
    delta: Delta
    finish_reason: Literal["stop", "length", "content_filter"] | None = None


class Chunk(BaseModel):
    id: str = Field(min_length=1)
    object: Literal["chat.completion.chunk"]
    created: int = Field(ge=0)
    model: str
    choices: list[StreamChoice] = Field(min_length=1, max_length=1)
    usage: Usage | None = None
