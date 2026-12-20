#!/bin/bash
# Administrator CloudShell only. Run from the root of the reviewed release.
set -euo pipefail
export AWS_DEFAULT_REGION=ap-south-2 AWS_PAGER=""
account=$(aws sts get-caller-identity --query Account --output text)
[[ $account == "$1" && $account =~ ^[0-9]{12}$ ]]
instance=i-014f2cbe2ea30c723
role=team-data-hub-github
provider="arn:aws:iam::$account:oidc-provider/token.actions.githubusercontent.com"
doc=team-data-hub-deploy
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sed -e "s/ACCOUNT_ID/$account/g" -e 's/OWNER_ID/153827006/g' -e 's/REPO_ID/1502984011/g' \
    docs/stage-8a/github-trust.json > "$tmp/trust.json"
sed -e "s/ACCOUNT_ID/$account/g" -e "s/INSTANCE_ID/$instance/g" \
    docs/stage-8a/github-deploy.json > "$tmp/policy.json"
providers=$(aws iam list-open-id-connect-providers --query 'OpenIDConnectProviderList[].Arn' --output json)
if jq -e --arg p "$provider" 'index($p) != null' <<<"$providers" >/dev/null; then
    aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$provider" |
      jq -e '.ClientIDList | index("sts.amazonaws.com") != null'
else
    aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com \
        --client-id-list sts.amazonaws.com
fi
if aws ssm get-document --name "$doc" --document-version 1 --document-format YAML \
  --query Content --output text > "$tmp/document" 2>"$tmp/error"; then
    diff -B -Z deploy/document.yml "$tmp/document"
else
    grep -q InvalidDocument "$tmp/error" || { cat "$tmp/error"; exit 1; }
    aws ssm create-document --name "$doc" --document-type Command --document-format YAML \
        --content file://deploy/document.yml --query DocumentDescription.Status
fi
# Never attach a policy to a pre-existing role with unknown trust.
aws iam create-role --role-name "$role" --assume-role-policy-document "file://$tmp/trust.json" --query Role.Arn
aws iam put-role-policy --role-name "$role" --policy-name Release --policy-document "file://$tmp/policy.json"
echo "AWS_DEPLOY_ROLE_ARN=arn:aws:iam::$account:role/$role"
