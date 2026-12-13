# No build step. Keep all paid API calls behind an explicit target.
.PHONY: help doctor demo search flow map adjacent booking calls interproc price route b1 \
        unit e2e test replay replay-booking replay-calls replay-price replay-route \
        lang-prepare lang1646 test-all llm

help:
	@echo 'Setup:      make doctor'
	@echo 'Local:      make search | flow | map | adjacent | booking | calls | interproc | price | route'
	@echo 'Course:     make b1 SA_HANDOUT=/path/to/sa-labs/handout'
	@echo 'Tests:      make unit | e2e | test | replay | test-all'
	@echo 'Recordings: make replay-booking | replay-calls | replay-price | replay-route'
	@echo 'JUnit:      make lang-prepare | lang1646 (first run downloads dependencies)'
	@echo 'Live API:   ./shrinklab api set -h, then make llm (sends source, may incur fees)'

doctor:
	@python3 -c 'import sys; print(sys.version); sys.exit(0 if sys.version_info >= (3, 9) else "Python 3.9+ required")'
	@javac -version
	@java -version
	@java src/Ast.java </dev/null
	@./shrinklab -h >/dev/null
	@echo 'Local reducer ready.'

demo: search

search:
	./shrinklab examples/array/SearchTest.java --oracle examples/array/check.sh
	@cat examples/array/.shrinklab/SearchTest.java

flow:
	./shrinklab examples/array/FlowTest.java --oracle examples/array/check.sh --max-checks 1

map:
	./shrinklab examples/map/MapTest.java --oracle examples/map/check.sh

adjacent:
	python3 tests/check_examples.py Examples.test_adjacent_keys

booking:
	./shrinklab examples/semantic/BookingTest.java --oracle examples/semantic/check.sh --max-checks 250

calls:
	./shrinklab examples/semantic/BookingCallsTest.java --oracle examples/semantic/check.sh --max-checks 250

interproc:
	./shrinklab examples/semantic/BookingCallsTest.java --oracle examples/semantic/check.sh --max-checks 3 \
	    -o examples/semantic/.shrinklab/interproc/BookingCallsTest.java

price:
	./shrinklab examples/semantic/PriceTest.java --oracle examples/semantic/check.sh --max-checks 250

route:
	./shrinklab examples/semantic/RouteTest.java --oracle examples/semantic/check.sh --max-checks 250

b1:
	@test -n "$$SA_HANDOUT" || { echo 'Set SA_HANDOUT to a built sa-labs/handout directory.' >&2; exit 1; }
	./shrinklab examples/lab/DeepChain.java --oracle examples/lab/check.sh --timeout 30

unit:
	python3 -m unittest discover -s tests -v

e2e:
	python3 tests/check_examples.py

test: unit e2e

replay:
	python3 examples/semantic/replay.py

replay-booking:
	python3 examples/semantic/replay.py BookingTest

replay-calls:
	python3 examples/semantic/replay.py BookingCallsTest

replay-price:
	python3 examples/semantic/replay.py PriceTest

replay-route:
	python3 examples/semantic/replay.py RouteTest

lang-prepare:
	python3 examples/lang1646/prepare.py

lang1646:
	python3 examples/lang1646/run.py

test-all: test booking calls price route replay lang1646

llm:
	./shrinklab examples/semantic/RouteTest.java --oracle examples/semantic/check.sh --llm --llm-rounds 1 \
	    -o examples/semantic/.shrinklab/live/RouteTest.java
