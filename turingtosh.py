from __future__      import annotations

from array            import array
from collections.abc import Callable, Iterator, Sequence
from dataclasses     import dataclass
from inspect         import signature
from operator        import index as to_index
from typing          import Any, Literal, TypeAlias
from types           import EllipsisType

TAPE_WIDTH: int = 7

BB1: int = 1
BB2: int = 6
BB3: int = 21
BB4: int = 107
BB5: int = 47_176_870

_BB_MARKS: dict[int, str] = {
    BB1 - 1: "BB1",
    BB2 - 1: "BB2",
    BB3 - 1: "BB3",
    BB4 - 1: "BB4",
    BB5 - 1: "BB5",
}

Action: TypeAlias = Callable[["Machine"], None]
Record: TypeAlias = tuple[
    int,
    str,
    str,
    int,
    int,
    Action,
    bytes,
    int,
    int,
    int,
    str,
    str,
]


class Error(Exception):
    pass


class errorstring:
    @staticmethod
    def socket_name(value: Any) -> Error:
        return Error(f"A socket name needs to be a non-empty string, not {value!r}.")

    @staticmethod
    def socket_link(value: Any) -> Error:
        return Error(f"A socket link needs to be 0 or 1, not {value!r}.")

    @staticmethod
    def socket_terminal(value: str) -> Error:
        return Error(f"{value} is terminal and cannot be associated with a tape link.")

    @staticmethod
    def jumper_operand(value: Any) -> Error:
        return Error(f"A jumper needs another Socket, not {type(value).__name__}.")

    @staticmethod
    def jumper_source() -> Error:
        return Error("A jumper needs a source socket with a read link.")

    @staticmethod
    def jumper_destination(name: str) -> Error:
        return Error(f"Destination socket {name!r} needs a link to write.")

    @staticmethod
    def jumper_direction(value: Any) -> Error:
        return Error(f"A jumper direction needs to be '>>' or '<<', not {value!r}.")

    @staticmethod
    def jumper_action(value: Any) -> Error:
        return Error(
            f"A jumper action needs to be callable, not {type(value).__name__}."
        )

    @staticmethod
    def jumper_signature(value: Any) -> Error:
        return Error(f"Action {value!r} needs to accept the Machine as its argument.")

    @staticmethod
    def jumper_terminal(value: str, action: Any) -> Error:
        return Error(f"A jumper into {value} must use stayhere, not {action!r}.")

    @staticmethod
    def machine_empty() -> Error:
        return Error("A machine needs at least one jumper.")

    @staticmethod
    def machine_jumper(value: Any) -> Error:
        return Error(f"A machine definition needs Jumpers, not {type(value).__name__}.")

    @staticmethod
    def machine_duplicate(home: str, read: int) -> Error:
        return Error(f"Socket {home!r} already has a jumper for link {read}.")

    @staticmethod
    def machine_start(value: Any) -> Error:
        return Error(f"A starting socket needs an unlinked Socket, not {value!r}.")

    @staticmethod
    def machine_missing_start(name: str) -> Error:
        return Error(f"Starting socket {name!r} is not part of this machine.")

    @staticmethod
    def machine_default_start() -> Error:
        return Error("No starting socket was supplied, and socket 'A' is not declared.")

    @staticmethod
    def machine_limit_type(value: Any) -> Error:
        return Error(
            "An execution limit needs a non-negative integer, "
            f"not {type(value).__name__}."
        )

    @staticmethod
    def machine_limit_value(value: int) -> Error:
        return Error(f"An execution limit cannot be negative, not {value}.")

    @staticmethod
    def machine_limit_missing() -> Error:
        return Error(
            "An execution limit is required; use machine(100) "
            "or machine(B, 100)."
        )

    @staticmethod
    def machine_arguments() -> Error:
        return Error("Use machine(limit) or machine(starting_socket, limit).")

    @staticmethod
    def machine_transition(home: str, read: int, step: int) -> Error:
        return Error(
            f"No jumper exists for socket {home!r} reading link {read} "
            f"at step {step}."
        )

    @staticmethod
    def machine_action_result(value: Any) -> Error:
        return Error(
            f"A jumper action needs to return None, not {type(value).__name__}."
        )

    @staticmethod
    def machine_movement(value: Any) -> Error:
        return Error(f"A head movement needs an integer distance, not {value!r}.")

    @staticmethod
    def machine_write(value: Any) -> Error:
        return Error(f"A tape write needs 0 or 1, not {value!r}.")

    @staticmethod
    def machine_index(value: Any, length: int) -> Error:
        return Error(
            f"Machine index {value!r} is out of range "
            f"for {length} recorded steps."
        )

    @staticmethod
    def machine_index_type(value: Any) -> Error:
        return Error(
            "A machine index needs an integer or slice, "
            f"not {type(value).__name__}."
        )


def _validate_action(action: Any) -> None:
    if not callable(action):
        raise errorstring.jumper_action(action)

    try:
        action_signature = signature(action)
    except (TypeError, ValueError):
        return

    try:
        action_signature.bind(object())
    except TypeError as exception:
        raise errorstring.jumper_signature(action) from exception


def _expand(
        tape    : list[int],
        head    : int,
        origin  : int,
        position: int,
) -> tuple[list[int], int, int]:
    if position < origin:
        amount = (
            (origin - position + TAPE_WIDTH - 1) // TAPE_WIDTH
        ) * TAPE_WIDTH
        tape   = [0] * amount + tape
        head  += amount
        origin -= amount

    right = origin + len(tape) - 1
    if position > right:
        amount = ((position - right + TAPE_WIDTH - 1) // TAPE_WIDTH) * TAPE_WIDTH
        tape   = tape + [0] * amount

    return tape, head, origin


def stayhere(machine: Machine) -> None:
    return None


def forward(machine: Machine) -> None:
    machine.move_head(1)


def backward(machine: Machine) -> None:
    machine.move_head(-1)


@dataclass(frozen=True, slots=True)
class Socket:
    name: str
    link: int | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.name, str)
            or not self.name
            or self.name != self.name.strip()
        ):
            raise errorstring.socket_name(self.name)
        if self.is_terminal and self.link is not None:
            raise errorstring.socket_terminal(self.name)
        if self.link is not None and type(self.link) is not int:
            raise errorstring.socket_link(self.link)
        if self.link not in (None, 0, 1):
            raise errorstring.socket_link(self.link)

    @property
    def is_halt(self) -> bool:
        return self.name == "HALT"

    @property
    def is_void(self) -> bool:
        return self.name == "VOID"

    @property
    def is_terminal(self) -> bool:
        return self.is_halt or self.is_void

    def __call__(self, link: int) -> Socket:
        if self.is_terminal:
            raise errorstring.socket_terminal(self.name)
        return Socket(self.name, link)

    def __and__(self, action: Action) -> tuple[Socket, Action]:
        _validate_action(action)
        return self, action

    def __rshift__(self, other: Socket | tuple[Socket, Action]) -> Jumper:
        return _make_jumper(self, other, ">>")

    def __lshift__(self, other: Socket | tuple[Socket, Action]) -> Jumper:
        return _make_jumper(self, other, "<<")

    def __str__(self) -> str:
        if self.link is None:
            return self.name
        return f"{self.name}({self.link})"

    def __repr__(self) -> str:
        return str(self)


@dataclass(frozen=True, slots=True)
class Jumper:
    home     : str
    into     : str
    direction: Literal[">>", "<<"]
    read     : int
    puts     : int | None
    move     : Action = stayhere

    def __post_init__(self) -> None:
        for name in (self.home, self.into):
            if not isinstance(name, str) or not name or name != name.strip():
                raise errorstring.socket_name(name)

        if self.home in ("HALT", "VOID"):
            raise errorstring.socket_terminal(self.home)
        if type(self.read) is not int or self.read not in (0, 1):
            raise errorstring.socket_link(self.read)
        if self.direction not in (">>", "<<"):
            raise errorstring.jumper_direction(self.direction)

        _validate_action(self.move)

        if self.into in ("HALT", "VOID"):
            if self.puts is not None:
                raise errorstring.socket_terminal(self.into)
            if self.move is not stayhere:
                raise errorstring.jumper_terminal(self.into, self.move)
        elif type(self.puts) is not int or self.puts not in (0, 1):
            raise errorstring.jumper_destination(self.into)

    def __and__(self, action: Action) -> Jumper:
        _validate_action(action)
        return Jumper(
            home     = self.home,
            into     = self.into,
            direction= self.direction,
            read     = self.read,
            puts     = self.puts,
            move     = action,
        )

    @property
    def action(self) -> Action:
        return self.move

    def __str__(self) -> str:
        home = Socket(self.home, self.read)
        into = (
            Socket(self.into)
            if self.into in ("HALT", "VOID")
            else Socket(self.into, self.puts)
        )
        left, right = (home, into) if self.direction == ">>" else (into, home)
        return f"{left} {self.direction} {right}"

    def __repr__(self) -> str:
        return str(self)


def _make_jumper(
        left     : Socket,
        right    : Socket | tuple[Socket, Action],
        direction: Literal[">>", "<<"],
) -> Jumper:
    if isinstance(right, tuple):
        if len(right) != 2 or not isinstance(right[0], Socket):
            raise errorstring.jumper_operand(right)
        target, action = right
    else:
        target = right
        action = stayhere

    if not isinstance(left, Socket):
        raise errorstring.jumper_operand(left)
    if not isinstance(target, Socket):
        raise errorstring.jumper_operand(target)

    home, into = (left, target) if direction == ">>" else (target, left)

    if home.is_terminal:
        raise errorstring.socket_terminal(home.name)
    if home.link is None:
        raise errorstring.jumper_source()
    if not into.is_terminal and into.link is None:
        raise errorstring.jumper_destination(into.name)

    return Jumper(
        home     = home.name,
        into     = into.name,
        direction= direction,
        read     = home.link,
        puts     = None if into.is_terminal else into.link,
        move     = action,
    )


@dataclass(frozen=True, slots=True, init=False)
class Info:
    _records  : tuple[Record, ...] | None
    _jumpers  : tuple[Jumper, ...]
    _trace    : bytes
    _width    : int
    _start    : str | None
    _selection: range

    def __init__(
            self,
            records  : Sequence[Record] | None = None,
            jumpers  : tuple[Jumper, ...] = (),
            trace    : bytes = b"",
            width    : int = 1,
            start    : str | None = None,
            selection: range | None = None,
    ) -> None:
        if records is not None:
            values = tuple(records)
            length = len(values)
        else:
            values = None
            length = len(trace) // width

        object.__setattr__(self, "_records", values)
        object.__setattr__(self, "_jumpers", jumpers)
        object.__setattr__(self, "_trace", trace)
        object.__setattr__(self, "_width", width)
        object.__setattr__(self, "_start", start)
        chosen = range(length) if selection is None else selection
        object.__setattr__(self, "_selection", chosen)

    def _copy(self, selection: range) -> Info:
        return Info(
            records   = self._records,
            jumpers   = self._jumpers,
            trace     = self._trace,
            width     = self._width,
            start     = self._start,
            selection = selection,
        )

    def _edge(self, step: int) -> Jumper:
        if self._width == 1:
            index = self._trace[step]
        else:
            offset = step * self._width
            index = int.from_bytes(
                self._trace[offset:offset + self._width],
                "little",
            )
        return self._jumpers[index]

    def _replay(self, tapes: bool = True) -> Iterator[Record]:
        if not self._selection:
            return

        if self._records is not None:
            for index in self._selection:
                yield self._records[index]
            return

        last = max(self._selection[0], self._selection[-1])
        tape = [0] * TAPE_WIDTH
        head = TAPE_WIDTH // 2
        orig = -head
        state = self._start
        saved: dict[int, Record] = {}
        selected = iter(self._selection)
        target   = next(selected, None)

        for index in range(last + 1):
            jumper = self._edge(index)
            read   = tape[head]
            oldpos = orig + head

            if jumper.puts is not None:
                tape[head] = jumper.puts

            state = jumper.into
            shift = (
                1 if jumper.move is forward
                else -1 if jumper.move is backward
                else 0
            )
            pos   = oldpos + shift
            tape, head, orig = _expand(tape, head, orig, pos)
            head = pos - orig

            keep = (
                index == target
                if self._selection.step > 0
                else index in self._selection
            )
            if keep:
                arrow = "->" if pos > oldpos else "<-" if pos < oldpos else ""
                record: Record = (
                    index,
                    jumper.home,
                    jumper.into,
                    read,
                    read if jumper.puts is None else jumper.puts,
                    jumper.move,
                    bytes(tape) if tapes else b"",
                    head,
                    orig,
                    pos,
                    str(jumper),
                    arrow,
                )
                if self._selection.step > 0:
                    yield record
                    target = next(selected, None)
                else:
                    saved[index] = record

            if state in ("HALT", "VOID"):
                break

        if self._selection.step < 0:
            for index in self._selection:
                if index in saved:
                    yield saved[index]

    def _values(self, field: int) -> Any:
        if field == 6:
            tapes = tuple(
                tuple(record[6])
                for record in self._replay()
            )
            if len(tapes) == 1:
                return tapes[0]
            return tapes

        if self._records is not None:
            values = tuple(record[field] for record in self._replay())
        elif field == 0:
            values = tuple(index for index in self._selection)
        elif field in (1, 2, 3, 4, 5, 10, 11):
            values = []
            for index in self._selection:
                jumper = self._edge(index)
                if field == 1:
                    value = jumper.home
                elif field == 2:
                    value = jumper.into
                elif field == 3:
                    value = jumper.read
                elif field == 4:
                    value = jumper.read if jumper.puts is None else jumper.puts
                elif field == 5:
                    value = jumper.move
                elif field == 10:
                    value = str(jumper)
                else:
                    value = (
                        "->" if jumper.move is forward
                        else "<-" if jumper.move is backward
                        else ""
                    )
                values.append(value)
            values = tuple(values)
        else:
            values = tuple(
                record[field]
                for record in self._replay(tapes=field == 6)
            )

        if len(values) == 1:
            return values[0]
        return values

    @property
    def step(self) -> int | tuple[int, ...]:
        return self._values(0)

    @property
    def home(self) -> str | tuple[str, ...]:
        return self._values(1)

    @property
    def into(self) -> str | tuple[str, ...]:
        return self._values(2)

    @property
    def read(self) -> int | tuple[int, ...]:
        return self._values(3)

    @property
    def puts(self) -> int | tuple[int, ...]:
        return self._values(4)

    @property
    def move(self) -> Action | tuple[Action, ...]:
        return self._values(5)

    @property
    def tape(self) -> tuple[int, ...] | tuple[tuple[int, ...], ...]:
        return self._values(6)

    @property
    def head(self) -> int | tuple[int, ...]:
        return self._values(7)

    @property
    def origin(self) -> int | tuple[int, ...]:
        return self._values(8)

    @property
    def position(self) -> int | tuple[int, ...]:
        return self._values(9)

    @property
    def transition(self) -> str | tuple[str, ...]:
        return self._values(10)

    @property
    def arrow(self) -> str | tuple[str, ...]:
        return self._values(11)

    def __len__(self) -> int:
        return len(self._selection)

    def __iter__(self) -> Iterator[Info]:
        for index in self._selection:
            yield self._copy(range(index, index + 1))

    def __getitem__(self, index: int | slice | EllipsisType) -> Info:
        if index is ...:
            return self
        if isinstance(index, slice):
            try:
                return self._copy(self._selection[index])
            except (TypeError, ValueError) as exception:
                raise errorstring.machine_index_type(index) from exception
        if isinstance(index, bool):
            raise errorstring.machine_index_type(index)
        try:
            position = self._selection[to_index(index)]
        except TypeError as exception:
            raise errorstring.machine_index_type(index) from exception
        except IndexError as exception:
            raise errorstring.machine_index(index, len(self)) from exception
        return self._copy(range(position, position + 1))

    def __str__(self) -> str:
        if not self._selection:
            return "No transitions executed."

        last_step  = max(self._selection[0], self._selection[-1])
        stepwidth  = len(str(last_step))
        jumpwidth  = 0
        has_arrow  = False

        if self._records is None:
            for index in self._selection:
                jumper = self._edge(index)
                jumpwidth = max(jumpwidth, len(str(jumper)))
                has_arrow = has_arrow or jumper.move in (forward, backward)
        else:
            for record in self._replay():
                jumpwidth = max(jumpwidth, len(record[10]))
                has_arrow = has_arrow or bool(record[11])

        base = len(f"|{' ' * stepwidth}| {' ' * jumpwidth} |")
        rowwidth = base + (5 if has_arrow else 0)
        lines = []

        for record in self._replay():
            step, transition, arrow = record[0], record[10], record[11]
            row = f"|{step:<{stepwidth}}| {transition:<{jumpwidth}} |"
            if arrow:
                row += f" {arrow} |"

            tape = record[6]
            head = record[7]
            cells = []

            for index, symbol in enumerate(tape):
                if index == head:
                    cells.append("◉ " if symbol else "◎ ")
                else:
                    cells.append("██" if symbol else "░░")

            lines.append(row)
            lines.append(" ".join(cells))

            if label := _BB_MARKS.get(record[0]):
                lines.append(f"{label} {'_' * max(0, rowwidth - len(label) - 1)}")

        return "\n".join(lines)

    def __repr__(self) -> str:
        return str(self)


class Machine:
    def __init__(self, *jumpers: Jumper) -> None:
        if not jumpers:
            raise errorstring.machine_empty()

        lookup: dict[tuple[str, int], int] = {}
        states: set[str]                   = set()

        for index, jumper in enumerate(jumpers):
            if not isinstance(jumper, Jumper):
                raise errorstring.machine_jumper(jumper)

            key = (jumper.home, jumper.read)
            if key in lookup:
                raise errorstring.machine_duplicate(jumper.home, jumper.read)

            lookup[key] = index
            states.add(jumper.home)
            if jumper.into not in ("HALT", "VOID"):
                states.add(jumper.into)

        self.jumpers  = tuple(jumpers)
        self.states   = frozenset(states)
        self._lookup  = lookup
        self._compact = all(
            jumper.move in (stayhere, forward, backward)
            for jumper in self.jumpers
        )
        self._width   = 1 if len(jumpers) <= 256 else 2 if len(jumpers) <= 65_536 else 4
        self._code    = "B" if self._width == 1 else "H" if self._width == 2 else "I"
        self._trace: array | bytes = array(self._code)
        self._records: list[Record] = []
        self._tape    = [0] * TAPE_WIDTH
        self._head    = TAPE_WIDTH // 2
        self._origin  = -self._head
        self._state: str | None = None
        self._start: str | None = None
        self._journal: list[tuple[int, int]] | None = None

    @property
    def tape(self) -> tuple[int, ...]:
        return tuple(self._tape)

    @property
    def head(self) -> int:
        return self._head

    @property
    def origin(self) -> int:
        return self._origin

    @property
    def position(self) -> int:
        return self._origin + self._head

    @property
    def state(self) -> str | None:
        return self._state

    @property
    def steps(self) -> int:
        return len(self)

    def _ensure(self, position: int) -> None:
        self._tape, self._head, self._origin = _expand(
            self._tape,
            self._head,
            self._origin,
            position,
        )

    def move_head(self, distance: int) -> None:
        if type(distance) is not int:
            raise errorstring.machine_movement(distance)
        position = self.position + distance
        self._ensure(position)
        self._head = position - self._origin

    def write(self, link: int, position: int | None = None) -> None:
        if type(link) is not int or link not in (0, 1):
            raise errorstring.machine_write(link)

        target = self.position if position is None else position
        if type(target) is not int:
            raise errorstring.machine_movement(target)

        self._ensure(target)
        index = target - self._origin
        old   = self._tape[index]
        if self._journal is not None:
            self._journal.append((target, old))
        self._tape[index] = link

    def _info(self, selection: range | None = None) -> Info:
        if selection is None:
            selection = range(len(self))
        if self._compact:
            if isinstance(self._trace, array):
                self._trace = self._trace.tobytes()
            return Info(
                jumpers   = self.jumpers,
                trace     = self._trace,
                width     = self._width,
                start     = self._start,
                selection = selection,
            )
        return Info(records=tuple(self._records), selection=selection)

    def __call__(
            self,
            start: Socket | int | None = None,
            limit: int | None = None,
    ) -> Info:
        if type(start) is int:
            if limit is not None:
                raise errorstring.machine_arguments()
            limit = start
            start = None
        elif start is not None and not isinstance(start, Socket):
            raise errorstring.machine_start(start)

        if limit is None:
            raise errorstring.machine_limit_missing()
        if type(limit) is not int:
            raise errorstring.machine_limit_type(limit)
        if limit < 0:
            raise errorstring.machine_limit_value(limit)

        if start is None:
            if "A" not in self.states:
                raise errorstring.machine_default_start()
            start = A
        if start.link is not None or start.is_terminal:
            raise errorstring.machine_start(start)
        if start.name not in self.states:
            raise errorstring.machine_missing_start(start.name)

        self._tape    = [0] * TAPE_WIDTH
        self._head    = TAPE_WIDTH // 2
        self._origin  = -self._head
        self._state   = start.name
        self._start   = start.name
        self._trace   = array(self._code)
        self._records = []

        for step in range(1, limit + 1):
            read   = self._tape[self._head]
            index = self._lookup.get((self._state, read))
            if index is None:
                raise errorstring.machine_transition(self._state, read, step)
            jumper = self.jumpers[index]

            oldtape   = self._tape
            oldhead   = self._head
            oldorigin = self._origin
            oldstate  = self._state
            oldpos    = self.position
            self._journal = None if self._compact else []

            try:
                if jumper.puts is not None:
                    self.write(jumper.puts)

                self._state = jumper.into
                if self._compact:
                    if jumper.move is forward:
                        self.move_head(1)
                    elif jumper.move is backward:
                        self.move_head(-1)
                    self._trace.append(index)
                else:
                    result = jumper.move(self)
                    if result is not None:
                        raise errorstring.machine_action_result(result)

                    puts  = read if jumper.puts is None else jumper.puts
                    arrow = (
                        "->" if self.position > oldpos
                        else "<-" if self.position < oldpos
                        else ""
                    )
                    record: Record = (
                        step - 1,
                        jumper.home,
                        jumper.into,
                        read,
                        puts,
                        jumper.move,
                        bytes(self._tape),
                        self._head,
                        self._origin,
                        self.position,
                        str(jumper),
                        arrow,
                    )
                    self._records.append(record)
            except BaseException:
                if self._compact:
                    if jumper.puts is not None:
                        oldtape[oldhead] = read
                else:
                    journal = self._journal
                    if journal is not None:
                        for position, oldvalue in reversed(journal):
                            index = position - oldorigin
                            if 0 <= index < len(oldtape):
                                oldtape[index] = oldvalue
                self._tape   = oldtape
                self._head   = oldhead
                self._origin = oldorigin
                self._state  = oldstate
                raise
            finally:
                self._journal = None

            if self._state in ("HALT", "VOID"):
                break

        return self._info()

    def __getitem__(self, index: int | slice | EllipsisType) -> Info:
        length = len(self)
        if index is ...:
            return self._info()
        if isinstance(index, slice):
            try:
                return self._info(range(length)[index])
            except (TypeError, ValueError) as exception:
                raise errorstring.machine_index_type(index) from exception
        if isinstance(index, bool):
            raise errorstring.machine_index_type(index)
        try:
            position = to_index(index)
        except TypeError as exception:
            raise errorstring.machine_index_type(index) from exception
        try:
            position = range(length)[position]
        except IndexError as exception:
            raise errorstring.machine_index(index, length) from exception
        return self._info(range(position, position + 1))

    def __iter__(self) -> Iterator[Info]:
        return iter(self._info())

    def __len__(self) -> int:
        if not self._compact:
            return len(self._records)
        if isinstance(self._trace, array):
            return len(self._trace)
        return len(self._trace) // self._width

    def __str__(self) -> str:
        transitions = ",\n".join(f"    {jumper}" for jumper in self.jumpers)
        return f"Machine(\n{transitions}\n)"

    def __repr__(self) -> str:
        return str(self)


HALT = Socket("HALT")
VOID = Socket("VOID")
A, B, C, D, E, F, G, H, I, J, K, L, M = (
    Socket(chr(value)) for value in range(ord("A"), ord("N"))
)
N, O, P, Q, R, S, T, U, V, W, X, Y, Z = (
    Socket(chr(value)) for value in range(ord("N"), ord("Z") + 1)
)

__all__ = (
    "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
    "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z",
    "HALT", "VOID", "Socket", "Jumper", "Machine", "Info", "Error", "errorstring",
    "Action", "stayhere", "forward", "backward", "TAPE_WIDTH",
    "BB1", "BB2", "BB3", "BB4", "BB5",
)
