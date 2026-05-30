TERRAFORM = terraform
PYTHON = python3
LAMBDA_SRC = src/lambda
PACKAGE_DIR = build

.PHONY: init plan apply destroy package lint

init:
	$(TERRAFORM) init terraform

plan:
	$(TERRAFORM) plan -input=false terraform

apply:
	$(TERRAFORM) apply -input=false terraform

destroy:
	$(TERRAFORM) destroy -auto-approve terraform

package:
	mkdir -p $(PACKAGE_DIR)
	cd $(LAMBDA_SRC) && zip -r ../$(PACKAGE_DIR)/lambda.zip .

lint:
	$(PYTHON) -m py_compile src/lambda/*.py
