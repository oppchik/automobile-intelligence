import torch
import torch.nn as nn

from avtointellekt.ml.scripts.common import CLASSES
from avtointellekt.ml.scripts.extract_features import load_model


class SeverityNet(nn.Module):
    def __init__(self, blocks=3, dropout=0.3):
        super().__init__()
        self.backbone = load_model()
        for p in self.backbone.parameters():
            p.requires_grad = False
        self.split = len(self.backbone._blocks) - blocks
        trainable = list(self.backbone._blocks[self.split:]) + [self.backbone._conv_head, self.backbone._bn1]
        for m in trainable:
            for p in m.parameters():
                p.requires_grad = True
        self.drop = nn.Dropout(dropout)
        self.fc = nn.Linear(1280, len(CLASSES))

    def train(self, mode=True):
        super().train(False)
        self.drop.train(mode)
        return self

    def forward(self, x):
        b = self.backbone
        with torch.no_grad():
            h = b._swish(b._bn0(b._conv_stem(x)))
            for block in b._blocks[:self.split]:
                h = block(h)
        for block in b._blocks[self.split:]:
            h = block(h)
        h = b._swish(b._bn1(b._conv_head(h)))
        return self.fc(self.drop(b._avg_pooling(h).flatten(1)))

    def trainable_state(self):
        keep = {}
        for name, p in self.named_parameters():
            if p.requires_grad:
                keep[name] = p.detach().clone()
        for name, buf in self.named_buffers():
            if any(name.startswith(f"backbone._blocks.{i}.") for i in range(self.split, len(self.backbone._blocks))) \
                    or name.startswith("backbone._bn1."):
                keep[name] = buf.detach().clone()
        return keep
