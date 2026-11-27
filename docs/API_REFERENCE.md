# API Reference

## Base URL

```
http://{host}:{port}/api/v1
```

Default: `http://127.0.0.1:8080/api/v1`

## Authentication

Currently no authentication required. Add via middleware for production.

## Endpoints

### Health Check

```
GET /health
```

**Response:**
```json
{
  "healthy": true,
  "state": "running",
  "components": {
    "memory": true,
    "modules": true,
    "tasks": true,
    "events": true,
    "decision": true,
    "pipeline": true,
    "adapters": true
  },
  "details": {}
}
```

### System Statistics

```
GET /stats
```

**Response:**
```json
{
  "tasks": {
    "queue": {
      "queued": 5,
      "wrapped": 2,
      "total_submitted": 100,
      "total_completed": 95,
      "total_rejected": 0,
      "total_removed": 3
    },
    "results": {
      "size": 50,
      "max_entries": 10000,
      "ttl": 3600
    },
    "workers": {
      "total": 4,
      "active": 2,
      "idle": 2
    }
  },
  "memory": {
    "count": 1234
  }
}
```

### Tasks

#### Get Task Status

```
GET /tasks/{task_id}
```

**Response:**
```json
{
  "task_id": "abc-123",
  "status": "completed",
  "result": {"output": "hello"},
  "error": null,
  "created_at": "2024-01-01T12:00:00",
  "started_at": "2024-01-01T12:00:01",
  "completed_at": "2024-01-01T12:00:02",
  "worker_id": "worker-0"
}
```

#### Get Task Result

```
GET /tasks/{task_id}/result
```

**Response:**
```json
{
  "task_id": "abc-123",
  "status": "completed",
  "result": {"output": "hello"},
  "error": null,
  "execution_time": 1.5
}
```

**Status Values:**
- `pending` - Submitted, not queued
- `queued` - In priority queue
- `running` - Executing
- `completed` - Success
- `failed` - Exception
- `cancelled` - Cancelled
- `timeout` - Execution timeout

### Memory

#### Store Memory

```
POST /memory
```

**Request:**
```json
{
  "key": "user:123",
  "value": {"name": "John", "age": 30},
  "tags": ["user", "profile"]
}
```

**Response:**
```json
{
  "id": "uuid",
  "key": "user:123",
  "value": {"name": "John", "age": 30},
  "tags": ["user", "profile"],
  "created_at": "2024-01-01T12:00:00",
  "updated_at": "2024-01-01T12:00:00"
}
```

#### Get Memory

```
GET /memory/{key}
```

**Response:** Same as store response.

#### Query Memory

```
POST /memory/query
```

**Request:**
```json
{
  "key": "user:123",           // Optional exact key match
  "tags": ["user"],            // Optional tag filter (all must match)
  "limit": 100,                // Max results (1-1000)
  "offset": 0                  // Pagination offset
}
```

**Response:**
```json
[
  {
    "id": "uuid",
    "key": "user:123",
    "value": {"name": "John"},
    "tags": ["user", "profile"],
    "created_at": "2024-01-01T12:00:00",
    "updated_at": "2024-01-01T12:00:00"
  }
]
```

### Decision

#### Make Decision

```
POST /decision
```

**Request:**
```json
{
  "context": {"user_id": "123", "preferences": {"theme": "dark"}},
  "options": ["option_a", "option_b", "option_c"],
  "criteria": {"prefer_dark": true},
  "metadata": {"request_id": "req-456"}
}
```

**Response:**
```json
{
  "decision": "option_a",
  "confidence": 0.5,
  "reasoning": "Default rule-based selection (first option)",
  "metadata": {"backend": "rule_based"}
}
```

## Error Responses

### 404 Not Found
```json
{
  "detail": "Task not found"
}
```

### 503 Service Unavailable
```json
{
  "detail": "Engine not running"
}
```

### 501 Not Implemented
```json
{
  "detail": "Direct coroutine execution not implemented"
}
```

### 422 Validation Error
```json
{
  "detail": [
    {
      "loc": ["body", "priority"],
      "msg": "Input should be greater than or equal to 0",
      "type": "greater_than_equal"
    }
  ]
}
```

## WebSocket (Planned)

Real-time task updates and event streaming.

## Rate Limiting

Not implemented. Add via middleware for production.

## CORS

Configured via `SHRP_API_CORS_ORIGINS` environment variable.
Default: `["*"]` (all origins)