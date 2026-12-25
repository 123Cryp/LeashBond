"""Offline stand-in for the `genlayer` SDK. Test-only, never deployed.

It covers the part of the SDK that LeashBond uses and is deliberately strict
about mistakes that only show up on a real node:

* storage maps cannot be assigned in `__init__` and check their value types;
* web and model calls work only inside a nondeterministic block;
* a block cannot capture the contract, and must return plain calldata;
* an exception that leaves a block is not catchable by the contract;
* `run_nondet_unsafe` runs the leader and then the validator for real, and a
  test can replace the leader's answer to play a dishonest leader.

It does not simulate leader rotation, real networks or real models.
"""

__all__ = ["gl", "TreeMap", "DynArray", "u256", "Address"]


class u256(int):
    def __new__(cls, value=0):
        value = int(value)
        if not 0 <= value < 2 ** 256:
            raise OverflowError("u256 out of range: " + str(value))
        return super().__new__(cls, value)


class _Spec:
    def __init__(self, kind, args):
        self.kind, self.args = kind, args


class TreeMap(dict):
    value_type = None

    def __class_getitem__(cls, args):
        return _Spec(cls, args)

    def __setitem__(self, key, value):
        if type(key) is not str:
            raise TypeError("storage key must be str")
        if self.value_type is not None and type(value) is not self.value_type:
            raise TypeError("storage value must be " + self.value_type.__name__ + ", got " + type(value).__name__)
        super().__setitem__(key, value)


class DynArray(list):
    def __class_getitem__(cls, args):
        return _Spec(cls, args)


class Address:
    def __init__(self, value):
        text = str(value)
        if len(text) != 42 or not text.startswith("0x"):
            raise ValueError("invalid address")
        int(text[2:], 16)
        self._text = text

    def __str__(self):
        return self._text

    def __eq__(self, other):
        return str(self).lower() == str(other).lower()

    def __hash__(self):
        return hash(str(self).lower())


class UserError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class NondetCrash(BaseException):
    """An exception escaped a nondeterministic block."""


class Undetermined(BaseException):
    """The validator disagreed with the leader; the transaction has no effect."""


class _State:
    inside = False
    forged_leader = None
    leader_done = None


def _check_calldata(value):
    if value is None or type(value) in (bool, int, str, bytes):
        return
    if type(value) is list:
        for item in value:
            _check_calldata(item)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise NondetCrash("calldata keys must be str")
            _check_calldata(item)
        return
    raise NondetCrash("not calldata: " + type(value).__name__)


def _check_closure(fn):
    for cell in (fn.__closure__ or ()):
        if isinstance(cell.cell_contents, _Contract):
            raise NondetCrash("the block captured the contract")
    if hasattr(fn, "__self__"):
        raise NondetCrash("the block is a bound method")


class _Vm:
    UserError = UserError

    class Return:
        def __init__(self, calldata):
            self.calldata = calldata

    @staticmethod
    def run_nondet_unsafe(leader_fn, validator_fn, /):
        for fn in (leader_fn, validator_fn):
            _check_closure(fn)
        if _State.inside:
            raise NondetCrash("nested block")
        _State.inside = True
        try:
            try:
                answer = leader_fn()
            except Exception as e:
                raise NondetCrash(repr(e))
            _check_calldata(answer)
            if _State.forged_leader is not None:
                answer = _State.forged_leader(answer)
            if _State.leader_done is not None:
                _State.leader_done()
            wrapped = answer if isinstance(answer, UserError) else _Vm.Return(answer)
            try:
                agreed = validator_fn(wrapped)
            except Exception:
                agreed = False
        finally:
            _State.inside = False
        if agreed is not True:
            raise Undetermined("validator disagreed")
        return answer


class _Response:
    def __init__(self, status, body):
        self.status, self.body = status, body


class _Web:
    handler = None

    def get(self, url, **kwargs):
        if not _State.inside:
            raise NondetCrash("web access outside a nondeterministic block")
        status, body = _Web.handler(url)
        return _Response(status, body)


class _Nondet:
    web = _Web()
    model = None

    def exec_prompt(self, prompt, response_format="text"):
        if not _State.inside:
            raise NondetCrash("model call outside a nondeterministic block")
        return _Nondet.model(prompt)


class _Write:
    def __call__(self, fn):
        fn.kind = "write"
        return fn

    @staticmethod
    def payable(fn):
        fn.kind = "payable"
        return fn


class _Public:
    write = _Write()

    @staticmethod
    def view(fn):
        fn.kind = "view"
        return fn


class _Message:
    sender_address = None
    value = u256(0)


class _Contract:
    def __new__(cls, *args, **kwargs):
        self = object.__new__(cls)
        for name, spec in cls.__annotations__.items():
            if isinstance(spec, _Spec):
                store = spec.kind()
                if spec.kind is TreeMap:
                    store.value_type = spec.args[1]
                object.__setattr__(self, name, store)
        object.__setattr__(self, "balance", 0)
        return self

    def __setattr__(self, name, value):
        spec = type(self).__annotations__.get(name)
        if name != "balance" and spec is None:
            raise AttributeError("undeclared storage field: " + name)
        if isinstance(spec, _Spec):
            raise AssertionError("storage containers cannot be assigned: " + name)
        if isinstance(spec, type) and type(value) is not spec:
            raise TypeError(name + " must be " + spec.__name__)
        object.__setattr__(self, name, value)


class _Evm:
    transfers = []

    @staticmethod
    def contract_interface(cls):
        class Proxy:
            def __init__(self, address):
                self.address = str(address).lower()

            def emit_transfer(self, *, value):
                _Evm.transfers.append((self.address, int(value)))
        return Proxy


class _GL:
    Contract = _Contract
    public = _Public()
    nondet = _Nondet()
    vm = _Vm()
    message = _Message()
    message_raw = {"datetime": None}
    evm = _Evm()


gl = _GL()
state = _State
