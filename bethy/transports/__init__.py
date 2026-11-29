"""WhatsApp transports: the ways owner messages reach BETHY.

Both transports (Meta Cloud API and the personal Go bridge) feed the
one shared message pipeline in :mod:`bethy.transports.pipeline`; they
differ only in how messages arrive and how replies are sent.
"""
