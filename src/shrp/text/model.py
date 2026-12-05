"""SHRP Core - Char-Level GPT Model."""

import torch
from torch import nn


class CharGPT(nn.Module):
    """Char-level GPT: token embedding, position embedding, N transformer blocks, LM head."""

    def __init__(  # noqa: PLR0913, PLR0917
        self,
        vocab_size: int,
        block_size: int,
        embedding_dim: int,
        num_layers: int,
        num_heads: int,
        seed: int = 42,
    ) -> None:
        super().__init__()
        torch.manual_seed(seed)
        self.block_size = block_size
        self.token_embedding = nn.Embedding(vocab_size, embedding_dim)
        self.position_embedding = nn.Embedding(block_size, embedding_dim)
        self.blocks = nn.ModuleList(
            [
                nn.TransformerEncoderLayer(embedding_dim, num_heads, batch_first=True)
                for _ in range(num_layers)
            ]
        )
        self.lm_head = nn.Linear(embedding_dim, vocab_size)
        causal_mask = torch.triu(torch.ones(block_size, block_size, dtype=torch.bool), diagonal=1)
        self.register_buffer("causal_mask", causal_mask, persistent=False)

    def forward(
        self, idx: torch.Tensor, targets: torch.Tensor | None = None
    ) -> tuple[torch.Tensor, torch.Tensor | None]:
        B, T = idx.shape
        tok_emb = self.token_embedding(idx)
        pos_emb = self.position_embedding(torch.arange(T, device=idx.device))
        x = tok_emb + pos_emb
        # Causal mask: each token attends only to itself and earlier tokens
        for block in self.blocks:
            x = block(x, src_mask=self.causal_mask[:T, :T])  # type: ignore[index, union-attr]
        logits = self.lm_head(x)

        loss = None
        if targets is not None:
            loss = nn.functional.cross_entropy(logits.view(-1, logits.size(-1)), targets.view(-1))
        return logits, loss

    def generate(
        self, idx: torch.Tensor, max_new_tokens: int, temperature: float = 1.0
    ) -> torch.Tensor:
        """Generate tokens autoregressively."""
        for _ in range(max_new_tokens):
            idx_cond = idx[:, -self.block_size :]
            logits, _ = self.forward(idx_cond)
            logits = logits[:, -1, :] / temperature
            probs = torch.softmax(logits, dim=-1)
            idx_next = torch.multinomial(probs, num_samples=1)
            idx = torch.cat([idx, idx_next], dim=1)
        return idx
