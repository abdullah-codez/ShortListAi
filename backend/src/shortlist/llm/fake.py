"""A scripted ModelPort for tests (docs/TESTING.md): no network, no provider SDK.

`FakeModelPort(script)` returns the next scripted item for each call: a Pydantic object of the
call's schema, or an exception to raise. It records what it was asked (role, prompt, input names,
image count) so tests can check the request without any model.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from shortlist.llm.port import PromptRef, Role, RunCtx, T


@dataclass(frozen=True)
class FakeCall:
    role: Role
    prompt: PromptRef
    inputs: Mapping[str, str]
    images: int
    schema: type[BaseModel]


class FakeModelPort:
    def __init__(self, script: Sequence[BaseModel | BaseException]) -> None:
        self._script = list(script)
        self.calls: list[FakeCall] = []

    async def structured(
        self,
        role: Role,
        prompt: PromptRef,
        inputs: Mapping[str, str],
        schema: type[T],
        *,
        images: Sequence[bytes] = (),
        run: RunCtx,
    ) -> T:
        self.calls.append(FakeCall(role, prompt, dict(inputs), len(images), schema))
        if not self._script:
            raise AssertionError("FakeModelPort: more calls than scripted outputs")
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if not isinstance(item, schema):
            raise AssertionError(
                f"FakeModelPort: scripted {type(item).__name__}, wanted {schema.__name__}"
            )
        return item
