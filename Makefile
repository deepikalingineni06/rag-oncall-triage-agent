.PHONY: install test demo measure serve

install:
	pip install -e ".[dev,api]"

test:
	pytest -q

demo:
	python -m triage --alarm alarms/lambda_throttle.json
	@echo
	python -m triage --alarm alarms/rds_connections_injection.json
	@echo
	python -m triage --alarm alarms/unknown_cert_expiry.json

measure:
	python scripts/measure.py $(BACKEND)

serve:
	uvicorn triage.api:app --reload
