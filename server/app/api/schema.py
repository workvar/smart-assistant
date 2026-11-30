"""Assemble the GraphQL schema and its FastAPI router."""
from __future__ import annotations

import strawberry
from strawberry.fastapi import GraphQLRouter
from strawberry.subscriptions import GRAPHQL_TRANSPORT_WS_PROTOCOL

from .mutations_device import DeviceMutations
from .mutations_knowledge import KnowledgeMutations
from .mutations_training import TrainingMutations
from .queries import Query
from .subscriptions import Subscription


@strawberry.type
class Mutation(KnowledgeMutations, TrainingMutations, DeviceMutations):
    pass


schema = strawberry.Schema(query=Query, mutation=Mutation, subscription=Subscription)


def graphql_router() -> GraphQLRouter:
    return GraphQLRouter(schema, multipart_uploads_enabled=True,
                         subscription_protocols=[GRAPHQL_TRANSPORT_WS_PROTOCOL])
